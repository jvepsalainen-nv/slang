#include "artifacts.h"
#include "control.h"
#include "native-api.h"
#include "slang-test/directory-util.h"
#include "trace.h"

#include <algorithm>
#include <array>
#include <condition_variable>
#include <deque>
#include <filesystem>
#include <fstream>
#include <optional>
#include <random>
#include <set>
#include <thread>
#include <unordered_map>

using namespace Slang;

namespace SlangTrial
{
namespace
{
enum class Policy
{
    Compatible,
    Resources,
    History
};
Policy policy = Policy::Compatible;
std::unordered_map<std::string, double> costs;
int deviceLimit = 0;

SlangResult discover(TestContext& context, const String& directory, List<String>& files)
{
    List<String> entries;
    SLANG_RETURN_ON_FAIL(DirectoryUtil::findFiles(directory, entries));
    for (const auto& entry : entries)
        if (accepts(context, entry))
            files.add(entry);
    List<String> children;
    SLANG_RETURN_ON_FAIL(DirectoryUtil::findDirectories(directory, children));
    for (const auto& child : children)
        SLANG_RETURN_ON_FAIL(discover(context, child, files));
    return SLANG_OK;
}

// Only source bytes cross this boundary. The coordinator parses in its selected order,
// using its own TestContext. Each lane owns at most one speculative read.
struct SourceSnapshot
{
    std::filesystem::path path;
    std::filesystem::file_time_type modified;
    String text;
    SlangResult status = SLANG_FAIL;

    void read(const String& name)
    {
        path = std::filesystem::u8path(name.getBuffer());
        std::error_code error;
        modified = std::filesystem::last_write_time(path, error);
        if (!error)
            status = File::readAllText(name, text);
    }

    const String* currentText() const
    {
        std::error_code error;
        if (SLANG_SUCCEEDED(status) && std::filesystem::last_write_time(path, error) == modified &&
            !error)
            return &text;
        // A failed read or a file changed since read-ahead uses native reads and retry diagnostics.
        return nullptr;
    }
};

template<typename Consume>
void readSources(const List<String>& files, int slots, const Consume& consume)
{
    struct Lane
    {
        std::mutex mutex;
        std::condition_variable_any changed;
        std::optional<SourceSnapshot> ready;
    };
    constexpr int maxReaders = 8;
    const Index count = std::min<Index>(files.getCount(), std::min(slots, maxReaders));
    std::array<Lane, maxReaders> lanes;
    std::vector<std::jthread> readers;
    for (Index i = 0; count > 1 && i < count; ++i)
    {
        try
        {
            readers.emplace_back(
                [&, i](std::stop_token stop)
                {
                    auto& lane = lanes[i];
                    for (Index j = i; j < files.getCount(); j += count)
                    {
                        std::unique_lock lock(lane.mutex);
                        if (!lane.changed.wait(lock, stop, [&] { return !lane.ready; }))
                            return;
                        auto& source = lane.ready.emplace();
                        try
                        {
                            source.read(files[j]);
                        }
                        catch (...)
                        {
                            // Let the synchronous native reader handle speculative I/O failures.
                            source.status = SLANG_FAIL;
                        }
                        lock.unlock();
                        lane.changed.notify_one();
                    }
                });
        }
        catch (const std::system_error&)
        {
            break; // Read unstaffed lanes synchronously when a thread cannot be started.
        }
    }
    for (Index j = 0; j < files.getCount(); ++j)
    {
        const Index i = j % count;
        if (size_t(i) >= readers.size())
        {
            consume(files[j], nullptr);
            continue;
        }
        auto& lane = lanes[i];
        std::unique_lock lock(lane.mutex);
        lane.changed.wait(lock, [&] { return lane.ready.has_value(); });
        auto source = std::move(*lane.ready);
        lane.ready.reset();
        lock.unlock();
        lane.changed.notify_one();
        consume(files[j], source.currentText());
    }
}

struct Work
{
    FileGroup group;
    std::vector<std::string> reservations;
    uint64_t admittedAtEnqueue = 0;
};

using Submit = std::function<void(FileGroup)>;
using Produce = std::function<void(const Submit&)>;

std::vector<std::string> reservations(const FileGroup& group)
{
    std::vector<std::string> result;
    for (const auto& output : group.outputs)
    {
        auto path = std::filesystem::u8path(output.getBuffer()).lexically_normal().generic_string();
#ifdef _WIN32
        std::transform(
            path.begin(),
            path.end(),
            path.begin(),
            [](unsigned char ch) { return char(std::tolower(ch)); });
#endif
        result.push_back(path);
    }
    const auto& id = group.path;
    if (id.endsWith("/replayContextMirrorFileCreation.internal") ||
        id.endsWith("/replayContextLoadLatestReplay.internal") ||
        id.endsWith("/replayContextFindLatestFolder.internal"))
        result.push_back(".slang-replays-test");
    // Both units snapshot the current directory. The coverage unit also creates
    // and removes an automatically named sidecar during one of its compilations.
    if (id == "slang-unit-test-tool/SlangcSeparateDebugInfoOutput.internal" ||
        id == "slang-unit-test-tool/SlangcCoverageManifestOutput.internal")
        result.push_back("*.dbg.spv");
    return result;
}

bool stopped(TestContext& context)
{
    if (cancellationRequested())
        context.stopSchedulingTests.store(true);
    return context.stopSchedulingTests.load();
}

void cancel(const FileGroup& group, Index begin = 0)
{
    for (Index i = begin; i < group.cases.getCount(); ++i)
        commitCase(group.cases[i].name.getBuffer(), "cancelled", -1);
}

void dispatch(TestContext& context, const Produce& produce)
{
    const int slots = context.options.serverCount;
    const size_t capacity = std::max(64, slots * 8);
    auto* parent = context.getTestReporter();
    std::mutex mutex;
    std::condition_variable changed;
    std::deque<Work> queue;
    std::set<std::string> owned;
    std::vector<std::unique_ptr<TestReporter>> reporters;
    uint64_t admissions = 0;
    int devices = 0;
    bool complete = false;

    auto eligible = [&](const Work& w)
    {
        if (w.group.usesDevice && devices >= deviceLimit)
            return false;
        return std::none_of(
            w.reservations.begin(),
            w.reservations.end(),
            [&](const auto& key) { return owned.count(key); });
    };
    auto worker = [&](int slot)
    {
        ArtifactContext artifactContext;
        context.setThreadIndex(slot);
        auto* reporter = reporters[slot].get();
        context.setTestReporter(reporter);
        TestReporter::SuiteScope suite(reporter, "tests");
        for (;;)
        {
            Work work;
            {
                std::unique_lock lock(mutex);
                auto chosen = queue.end();
                // Recompute iterators under the lock after each wakeup. A producer may append
                // while this worker sleeps, and another worker may consume any eligible group.
                changed.wait(
                    lock,
                    [&]
                    {
                        if ((complete && queue.empty()) || stopped(context))
                            return true;
                        chosen = std::find_if(queue.begin(), queue.end(), eligible);
                        if (chosen == queue.end())
                            return false;
                        if (policy != Policy::Compatible &&
                            admissions - chosen->admittedAtEnqueue < uint64_t(2 * slots))
                        {
                            bool preferDevice = devices * 2 < slots;
                            auto mixed = std::find_if(
                                chosen,
                                queue.end(),
                                [&](const Work& w)
                                { return w.group.usesDevice == preferDevice && eligible(w); });
                            if (mixed != queue.end())
                                chosen = mixed;
                        }
                        work = std::move(*chosen);
                        queue.erase(chosen);
                        owned.insert(work.reservations.begin(), work.reservations.end());
                        devices += work.group.usesDevice;
                        ++admissions;
                        trace(
                            "admitted",
                            {{"group", work.group.path.getBuffer()},
                             {"slot", slot},
                             {"queued", queue.size()},
                             {"device_groups", devices},
                             {"reservations", work.reservations}});
                        return true;
                    });
            }
            if (!work.group.cases.getCount())
                break;
            changed.notify_all();
            artifacts().products.clear();
            Index i = 0;
            for (; i < work.group.cases.getCount() && !stopped(context); ++i)
            {
                const auto& item = work.group.cases[i];
                artifacts().outputs = item.outputs;
                if (!verifyProducts(artifacts().products, item.name.getBuffer()))
                {
                    infrastructureFailure();
                    TestReporter::TestScope test(reporter, item.name);
                    reporter->message(
                        TestMessageType::RunError,
                        "module changed since its producer completed");
                    reporter->addResult(TestResult::Fail);
                    continue;
                }
                item.execute();
            }
            artifacts().outputs.clear();
            artifacts().products.clear();
            if (!context.isRetry)
                cancel(work.group, i);
            {
                std::lock_guard lock(mutex);
                devices -= work.group.usesDevice;
                for (const auto& key : work.reservations)
                    owned.erase(key);
                trace("group_done", {{"group", work.group.path.getBuffer()}, {"slot", slot}});
            }
            changed.notify_all();
        }
        context.setTestReporter(nullptr);
    };
    for (int i = 0; i < slots; ++i)
    {
        auto reporter = std::make_unique<TestReporter>();
        reporter->init(context.options, true);
        reporters.push_back(std::move(reporter));
    }
    List<std::thread> threads;
    for (int i = 0; i < slots; ++i)
        threads.add(std::thread(worker, i));
    produce(
        [&](FileGroup group)
        {
            if (!group.cases.getCount())
                return;
            auto keys = reservations(group);
            for (const auto& item : group.cases)
            {
                registerCase(item.name.getBuffer(), context.isRetry);
                trace(
                    "manifest",
                    {{"case", item.name.getBuffer()},
                     {"group", group.path.getBuffer()},
                     {"retry", context.isRetry},
                     {"device_group", group.usesDevice}});
            }
            std::unique_lock lock(mutex);
            changed.wait(lock, [&] { return queue.size() < capacity || stopped(context); });
            if (stopped(context))
            {
                if (!context.isRetry)
                    cancel(group);
                return;
            }
            trace("queued", {{"group", group.path.getBuffer()}, {"queued", queue.size() + 1}});
            queue.push_back({std::move(group), std::move(keys), admissions});
            lock.unlock();
            changed.notify_all();
        });
    {
        std::lock_guard lock(mutex);
        complete = true;
        trace("discovery_complete", {{"queued", queue.size()}});
    }
    changed.notify_all();
    for (auto& thread : threads)
        thread.join();
    if (!context.isRetry)
        for (const auto& work : queue)
            cancel(work.group);
    for (const auto& reporter : reporters)
        parent->consolidateWith(reporter.get());
}

SlangResult configure(const Options& options)
{
    const int slots = options.serverCount;
    std::string mode =
        std::getenv("SLANG_CPP_SCHEDULE") ? std::getenv("SLANG_CPP_SCHEDULE") : "compatible";
    if (options.testScheduleHistory.getLength())
        mode = "history";
    if (mode == "resources")
        policy = Policy::Resources;
    else if (mode == "history")
    {
        policy = Policy::History;
        auto path = options.testScheduleHistory.getLength()
                        ? options.testScheduleHistory.getBuffer()
                        : std::getenv("SLANG_CPP_HISTORY");
        if (!path)
            return SLANG_E_INVALID_ARG;
        std::ifstream in(std::filesystem::u8path(path));
        auto history = Json::parse(in, nullptr, false);
        if (!history.is_object())
            return SLANG_E_INVALID_ARG;
        for (const auto& [key, seconds] : history.items())
        {
            if (!seconds.is_number() || seconds.get<double>() < 0)
                return SLANG_E_INVALID_ARG;
            costs.emplace(key, seconds.get<double>());
        }
    }
    else if (mode != "compatible")
        return SLANG_E_INVALID_ARG;
    deviceLimit = slots;
    if (auto limit = std::getenv("SLANG_CPP_DEVICE_PERMITS"))
    {
        char* end = nullptr;
        long value = std::strtol(limit, &end, 10);
        if (*end || value < 1 || value > slots)
            return SLANG_E_INVALID_ARG;
        deviceLimit = int(value);
    }
    return SLANG_OK;
}
} // namespace

void dispatchUnits(
    TestContext& context,
    const List<String>& names,
    const List<RenderApiFlags>& apis,
    const RunItem& run)
{
    dispatch(
        context,
        [&](const Submit& submit)
        {
            List<Index> order;
            for (Index i = 0; i < names.getCount(); ++i)
                order.add(i);
            if (policy == Policy::History)
            {
                auto cost = [&](Index i)
                {
                    auto it = costs.find(names[i].getBuffer());
                    return it == costs.end() ? 0.0 : it->second;
                };
                std::stable_sort(
                    order.begin(),
                    order.end(),
                    [&](Index a, Index b) { return cost(a) > cost(b); });
            }
            for (Index i : order)
            {
                FileGroup group;
                group.path = names[i];
                group.usesDevice = (apis[i] & ~(RenderApiFlag::CPU | RenderApiFlag::LLVM)) != 0;
                group.cases.add({names[i], [&, i] { run(int(i)); }});
                submit(std::move(group));
            }
        });
}

SlangResult runSuite(TestContext& context, TestCategory* unit, TestCategory* smoke)
{
    auto& options = context.options;
    if (!options.dryRun)
        beginAccounting();
    if (options.defaultSpawnType == SpawnType::Default)
        options.defaultSpawnType = SpawnType::UseTestServer;
    if (options.serverCount <= 0 ||
        (options.defaultSpawnType != SpawnType::UseTestServer &&
         options.defaultSpawnType != SpawnType::UseFullyIsolatedTestServer))
        return SLANG_E_INVALID_ARG;
    SLANG_RETURN_ON_FAIL(configure(options));
    auto* reporter = context.getTestReporter();
    context.setThreadIndex(options.serverCount);
    context.setTestReporter(reporter);
    List<String> files;
    SLANG_RETURN_ON_FAIL(discover(context, options.testDir, files));
    for (const auto& path : options.testPrefixes)
        if (File::exists(path) && accepts(context, path) && files.indexOf(path) < 0)
            files.add(path);
    files.sort();
    if (options.shuffleTests)
    {
        std::mt19937 order(options.shuffleSeed);
        std::shuffle(files.begin(), files.end(), order);
    }
    if (policy == Policy::History)
    {
        auto cost = [&](const String& name)
        {
            auto it = costs.find(name.getBuffer());
            return it == costs.end() ? 0.0 : it->second;
        };
        std::stable_sort(
            files.begin(),
            files.end(),
            [&](const String& a, const String& b) { return cost(a) > cost(b); });
    }
    if (options.explicitTestOrder)
    {
        auto rank = [&](const String& path)
        {
            Index i = 0;
            for (const auto& prefix : options.testPrefixes)
            {
                if (path.startsWith(prefix) || TestToolUtil::getSubtestIndex(prefix, path) >= 0)
                    break;
                ++i;
            }
            return i;
        };
        std::stable_sort(
            files.begin(),
            files.end(),
            [&](const String& a, const String& b) { return rank(a) < rank(b); });
    }
    {
        TestReporter::SuiteScope suite(reporter, "tests");
        dispatch(
            context,
            [&](const Submit& submit)
            {
                readSources(
                    files,
                    options.serverCount,
                    [&](const String& path, const String* source)
                    {
                        FileGroup group;
                        group.path = path;
                        if (SLANG_FAILED(prepareFile(context, group, source)))
                        {
                            group.cases.clear();
                            group.cases.add(
                                {path,
                                 [&, path]
                                 {
                                     auto* r = context.getTestReporter();
                                     TestReporter::TestScope test(r, path);
                                     r->message(
                                         TestMessageType::RunError,
                                         "unable to prepare native file directives");
                                     r->addResult(TestResult::Fail);
                                 }});
                        }
                        submit(std::move(group));
                    });
            });
    }
    {
        TestReporter::SuiteScope suite(reporter, "unit tests");
        for (bool retry : {false, true})
        {
            if (retry &&
                (stopped(context) || options.disableRetries || !context.failedUnitTests.getCount()))
                break;
            context.isRetry = retry;
            if (retry)
            {
                options.testPrefixes = context.failedUnitTests;
                context.failedUnitTests.clear();
            }
            SLANG_RETURN_ON_FAIL(runModule(context, "slang-unit-test-tool", unit, smoke));
            SLANG_RETURN_ON_FAIL(runModule(context, "gfx-unit-test-tool", unit, nullptr));
        }
    }
    if (!stopped(context) && !options.disableRetries &&
        context.failedFileTests.getCount() <= Options::kFileRetryLimit)
    {
        TestReporter::SuiteScope suite(reporter, "tests");
        context.isRetry = true;
        context.setThreadIndex(0);
        context.setTestReporter(reporter);
        ArtifactContext artifactContext;
        for (auto& file : context.failedFileTests)
            retryFile(context, file);
    }
    context.setThreadIndex(0);
    context.setTestReporter(reporter);
    return SLANG_OK;
}
} // namespace SlangTrial
