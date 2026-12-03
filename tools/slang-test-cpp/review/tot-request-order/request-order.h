#pragma once

#include "../slang-test/device-order.h"
#include "../slang-test/slang-test-optimization-options.h"
#include "control.h"
#include "trace.h"

#include <algorithm>
#include <charconv>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <filesystem>
#include <fstream>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <tuple>
#include <vector>

namespace SlangTrial::RequestOrder
{
using Clock = std::chrono::steady_clock;
using Mapping = std::tuple<std::string, std::string, int>;
enum class Policy
{
    Disabled,
    Home,
    Fifo,
    Key
};
struct Lane
{
    bool busy = false, reserved = false;
    int lastKey = -1;
};
struct Request
{
    uint64_t ticket = 0;
    int home, api = -1, key = -1, physical = -1, skipped = 0;
    std::string group, name;
    Clock::time_point ready;
};
inline Policy policy = Policy::Disabled;
inline std::mutex mutex;
inline std::condition_variable changed;
inline std::vector<Lane> lanes;
inline std::deque<Request*> waiting;
inline std::map<Mapping, int> mapping;
inline std::set<std::string> files;
inline int owners = 0, windowUs = 1000;
inline uint64_t counter = 0, openThrough = 0;
inline thread_local std::string group;
inline thread_local bool movable = false;
inline constexpr auto cancelPoll = std::chrono::milliseconds(15);
inline std::string testGate, testPrivate;
inline std::filesystem::path testRelease;
inline int testHome = -1;
inline std::atomic_bool testPaused = false;

inline bool stopping(std::atomic<bool>& stop)
{
    if (stop.load())
        return true;
    if (!cancellationRequested())
        return false;
    stop.store(true);
    return true;
}

inline bool number(const std::string& text, int& value)
{
    auto end = text.data() + text.size();
    auto result = std::from_chars(text.data(), end, value);
    return result.ec == std::errc{} && result.ptr == end && value >= 0;
}

inline bool configure(int count, bool explicitOrder)
{
    const char* mode = std::getenv("SLANG_TOT_REQUEST_POLICY");
    if (!mode || !DeviceOrder::primary)
        return true;
    if (!DeviceOrder::training)
        return false;
    const std::string s(mode);
    if (s == "home")
        policy = Policy::Home;
    else if (s == "fifo")
        policy = Policy::Fifo;
    else if (s == "key")
        policy = Policy::Key;
    else
        return false;
    if (explicitOrder && policy != Policy::Home)
        return false;
    owners = count;
    if (auto* env = std::getenv("SLANG_TOT_REQUEST_OWNERS"))
        if (!number(env, owners) || owners < 1 || owners > count)
            return false;
    if (auto* env = std::getenv("SLANG_TOT_REQUEST_WINDOW_US"))
        if (!number(env, windowUs) || windowUs > 5000)
            return false;
    std::ifstream in{std::filesystem::path(DeviceOrder::env(L"SLANG_TOT_REQUEST_MANIFEST"))};
    std::string line, f, c;
    while (std::getline(in, line))
    {
        std::istringstream row(line);
        std::string a, k, extra;
        int api, key;
        if (!(row >> f >> c >> a >> k) || (row >> extra) || !number(a, api) || !number(k, key) ||
            !mapping.emplace(Mapping(f, c, api), key).second)
            return false;
        files.insert(f);
    }
    if (!in.eof() || mapping.empty())
        return false;
    if (auto* gate = std::getenv("SLANG_TOT_REQUEST_TEST_GATE"))
    {
        testGate = gate;
        if (testGate != "cancel-held" && testGate != "kill-before-send")
            return false;
        if (auto* file = std::getenv("SLANG_TOT_REQUEST_TEST_PRIVATE_FILE"))
            testPrivate = file;
        if (testGate == "cancel-held" && testPrivate.empty())
            return false;
        testRelease = DeviceOrder::directory / "release-migrated-worker";
    }
    lanes.resize(count);
    trace(
        "request_config",
        {{"policy", s},
         {"owners", owners},
         {"slots", count},
         {"window_us", windowUs},
         {"max_bypass", 2 * count},
         {"manifest_rows", mapping.size()}});
    return true;
}

// Logical file ownership, its reporter and all reservations stay on the invoking thread.
// A group outside the trained subset has exclusive use of its home for its entire lifetime.
struct Group
{
    int home;
    bool protectedHome = false;
    Group(int index, const char* path, bool retry, std::atomic<bool>& stop)
        : home(index)
    {
        if (policy == Policy::Disabled)
            return;
        group = DeviceOrder::fileID(path);
        movable = !retry && files.count(DeviceOrder::hex(group)) != 0;
        protectedHome = !movable && policy != Policy::Home;
        if (protectedHome)
        {
            std::unique_lock lock(mutex);
            if (testGate == "cancel-held" && group == testPrivate)
            {
                testHome = home;
                changed.notify_all();
                while (!lanes[home].busy && !stopping(stop))
                    changed.wait_for(lock, cancelPoll);
            }
            lanes[home].reserved = true;
            if (lanes[home].busy && !testGate.empty())
                trace("request_group_wait", {{"group", group}, {"home", home}});
            while (lanes[home].busy && !stopping(stop))
                changed.wait_for(lock, cancelPoll);
            if (stopping(stop))
                trace("request_group_cancelled", {{"group", group}, {"home", home}});
        }
    }
    ~Group()
    {
        if (protectedHome)
        {
            std::lock_guard lock(mutex);
            lanes[home].reserved = false;
            changed.notify_all();
        }
        movable = false;
        group.clear();
    }
};

inline int backend(const std::string& arg)
{
    if (arg == "-dx11" || arg == "-d3d11")
        return 1;
    if (arg == "-dx12" || arg == "-d3d12")
        return 2;
    if (arg == "-vk" || arg == "-vulkan")
        return 3;
    if (arg == "-metal")
        return 4;
    if (arg == "-wgpu" || arg == "-webgpu")
        return 7;
    if (arg == "-cpu" || arg == "-cuda" || arg == "-llvm")
        return 0;
    return -1;
}

inline void identify(Request& r, bool ordinary, const Json& params)
{
    if (!ordinary || !movable || !DeviceOrder::file || !DeviceOrder::test ||
        DeviceOrder::fileID(DeviceOrder::file) != group || DeviceOrder::test != r.name ||
        !params.contains("toolName") || params["toolName"] != "render-test")
        return;
    const auto& args = params.at("args");
    // The pinned runner prepends its default Slang optimization to the complete command.
    // Keep an explicit source-position check for both native spellings.
    size_t source = 0;
    if (args.size() >= 3 && args[0] == "-Xslang" &&
        Slang::SlangTest::isSlangOptimizationArg(Slang::String(args[1].get_ref<const std::string&>().c_str())))
        source = 2;
    if (args.size() < source + 5 ||
        DeviceOrder::fileID(args[source].get_ref<const std::string&>().c_str()) != group ||
        args[args.size() - 3] != "--slang-tot-device-owner" ||
        args[args.size() - 2] != DeviceOrder::file || args.back() != r.name)
        return;
    int api = -1;
    bool cached = false;
    for (size_t i = source + 1; i + 3 < args.size(); ++i)
    {
        const auto& arg = args[i].get_ref<const std::string&>();
        if (arg == "-only-startup" || arg == "-compile-only")
            return;
        if (arg == "-cache-rhi-device")
            cached = true;
        int found = backend(arg);
        if (found == 0 || (found > 0 && api > 0 && found != api))
            return;
        if (found > 0)
            api = found;
    }
    if (!cached || api < 0)
        return;
    auto it = mapping.find({DeviceOrder::hex(group), DeviceOrder::hex(r.name), api});
    if (it != mapping.end())
    {
        r.api = api;
        r.key = it->second;
    }
}

// FIFO and key use the same physical-lane selector. Only the ready-request selector differs.
inline int laneFor(const Request& r)
{
    if (policy == Policy::Home || r.key < 0)
        return lanes[r.home].busy ? -1 : r.home;
    int best = -1;
    for (int i = 0; i < owners; ++i)
    {
        if (lanes[i].busy || lanes[i].reserved)
            continue;
        if (testGate == "cancel-held" && i != testHome)
            continue;
        if (best < 0 || std::pair(lanes[i].lastKey == r.key, i == r.home) >
                            std::pair(lanes[best].lastKey == r.key, best == r.home))
            best = i;
    }
    return best;
}

inline Clock::time_point grant(std::atomic<bool>& stop)
{
    const auto never = Clock::time_point::max();
    while (true)
    {
        if (stopping(stop))
            return never;
        std::vector<Request*> ready;
        Request* selected = nullptr;
        for (auto* r : waiting)
        {
            if (laneFor(*r) < 0)
                continue;
            if (r->key < 0 || policy == Policy::Home)
            {
                selected = r;
                break;
            }
            ready.push_back(r);
        }
        if (!selected)
        {
            if (ready.empty())
                return never;
            auto* first = ready.front();
            if (first->ticket > openThrough)
            {
                auto limit = first->ready + std::chrono::microseconds(windowUs);
                if (ready.size() < size_t(std::min(4, owners)) && Clock::now() < limit)
                    return limit;
                openThrough = counter;
            }
            selected = first;
            if (policy == Policy::Key)
            {
                auto priority = [](Request* r)
                {
                    return std::tuple(
                        r->skipped < 2 * int(lanes.size()),
                        r->skipped >= 2 * int(lanes.size()) ? r->ticket : uint64_t(0),
                        lanes[laneFor(*r)].lastKey != r->key,
                        r->key,
                        r->ticket);
                };
                for (auto* r : ready)
                    if (r->ticket <= openThrough && priority(r) < priority(selected))
                        selected = r;
            }
        }
        std::vector<uint64_t> overtaken;
        for (auto* r : ready)
            if (selected->key >= 0 && r->ticket < selected->ticket)
            {
                ++r->skipped;
                overtaken.push_back(r->ticket);
            }
        int lane = laneFor(*selected);
        selected->physical = lane;
        auto& state = lanes[lane];
        state.busy = true;
        // Use the physical lane only for this native invocation and its transport replay.
        if (selected->key >= 0)
            trace(
                "request_pick",
                {{"ticket", selected->ticket},
                 {"physical", lane},
                 {"last_key", state.lastKey},
                 {"overtaken", overtaken},
                 {"skipped", selected->skipped},
                 {"ready_eligible", ready.size()},
                 {"wait_us",
                  std::chrono::duration_cast<std::chrono::microseconds>(
                      Clock::now() - selected->ready)
                      .count()}});
        waiting.erase(std::find(waiting.begin(), waiting.end(), selected));
        changed.notify_all();
    }
}

class Lease
{
    Request r;
    std::atomic<bool>& stop;
    bool managed = false, success = false, rejected = false, markedForTest = false;

public:
    Lease(
        int home,
        const std::string& name,
        bool ordinary,
        const Json& params,
        std::atomic<bool>& stopFlag)
        : r{0, home}, stop(stopFlag)
    {
        if (policy == Policy::Disabled || home < 0 || size_t(home) >= lanes.size())
        {
            r.physical = home;
            return;
        }
        managed = true;
        r.group = group;
        r.name = name;
        identify(r, ordinary, params);
        if (!testGate.empty() && params.contains("toolName") && params["toolName"] == "render-test")
            trace("request_control_classification", {{"group", r.group}, {"case", name},
                  {"ordinary", ordinary}, {"movable", movable}, {"key", r.key},
                  {"owner_file", DeviceOrder::file ? DeviceOrder::file : ""},
                  {"owner_case", DeviceOrder::test ? DeviceOrder::test : ""}, {"args", params.at("args")}});
        std::unique_lock lock(mutex);
        r.ticket = ++counter;
        r.ready = Clock::now();
        if (r.key >= 0)
            trace(
                "request_ready",
                {{"ticket", r.ticket},
                 {"group", group},
                 {"case", name},
                 {"home", home},
                 {"api", r.api},
                 {"key", r.key},
                 {"args", params.at("args")}});
        waiting.push_back(&r);
        changed.notify_all();
        while (r.physical < 0)
        {
            if (cancelled("queued"))
            {
                waiting.erase(std::find(waiting.begin(), waiting.end(), &r));
                changed.notify_all();
                break;
            }
            const auto deadline = grant(stop);
            if (r.physical >= 0)
                break;
            changed.wait_until(lock, std::min(deadline, Clock::now() + cancelPoll));
        }
    }
    Lease(const Lease&) = delete;
    int physical() const { return r.physical; }
    uint64_t ticket() const { return r.ticket; }
    void acknowledged(bool reusable) { success = reusable; }
    bool cancelled(const char* stage)
    {
        if (!managed || (!rejected && !stopping(stop)))
            return false;
        if (!rejected)
            trace(
                "request_cancelled",
                {{"ticket", r.ticket},
                 {"case", r.name},
                 {"group", r.group},
                 {"home", r.home},
                 {"physical", r.physical},
                 {"stage", stage}});
        rejected = true;
        return true;
    }
    void testBeforeSend(unsigned long pid, int replay)
    {
        if (testGate.empty() || !managed || r.key < 0 || r.physical == r.home || replay ||
            testPaused.exchange(true))
            return;
        markedForTest = true;
        trace(
            "request_control_granted",
            {{"ticket", r.ticket},
             {"pid", pid},
             {"home", r.home},
             {"physical", r.physical},
             {"case", r.name},
             {"gate", testGate}});
        while (!stopping(stop) && !std::filesystem::exists(testRelease))
            std::this_thread::sleep_for(cancelPoll);
    }
    void testAfterWrite()
    {
        if (markedForTest)
        {
            trace("request_control_written", {{"ticket", r.ticket}});
            markedForTest = false;
        }
    }
    ~Lease()
    {
        if (!managed || r.physical < 0)
            return;
        std::lock_guard lock(mutex);
        auto& state = lanes[r.physical];
        state.lastKey = success ? r.key : -1;
        state.busy = false;
        changed.notify_all();
    }
};
} // namespace SlangTrial::RequestOrder
