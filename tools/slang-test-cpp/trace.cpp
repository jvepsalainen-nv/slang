#include "trace.h"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <string>
#include <unordered_set>

namespace SlangTrial
{
namespace
{
std::atomic_bool failed{false};
bool accounting = false;
std::mutex accountMutex;
std::unordered_set<std::string> selected, terminal;
struct Trace
{
    std::mutex mutex;
    const std::chrono::steady_clock::time_point start = std::chrono::steady_clock::now();
    const int64_t epoch = std::chrono::duration_cast<std::chrono::nanoseconds>(
                              std::chrono::system_clock::now().time_since_epoch())
                              .count();
    FILE* out = nullptr;
    Trace()
    {
        if (const char* path = std::getenv("SLANG_CPP_EVENTS"))
        {
            out = std::fopen(path, "wbx");
            if (!out)
            {
                std::perror("create trial event ledger");
                failed = true;
            }
        }
    }
    ~Trace()
    {
        if (out)
            std::fclose(out);
    }
};
} // namespace
void trace(const char* type, Json data)
{
    static Trace log;
    if (!log.out)
        return;
    std::lock_guard lock(log.mutex);
    data["event"] = type;
    data["run"] = log.epoch;
    data["us"] = std::chrono::duration_cast<std::chrono::microseconds>(
                     std::chrono::steady_clock::now() - log.start)
                     .count();
    std::string line = data.dump(-1, ' ', false, Json::error_handler_t::replace);
    if (std::fprintf(log.out, "%s\n", line.c_str()) < 0 || std::fflush(log.out) != 0)
        failed = true;
}
void beginAccounting()
{
    accounting = true;
}

void registerCase(const char* name, bool retry)
{
    if (!accounting || retry)
        return;
    std::lock_guard lock(accountMutex);
    if (!selected.emplace(name).second)
    {
        failed = true;
        trace("duplicate_selection", {{"case", name}});
    }
}

void commitCase(const char* name, const char* event, int result)
{
    if (!accounting)
        return;
    std::lock_guard lock(accountMutex);
    if (!terminal.emplace(name).second)
    {
        failed = true;
        trace("duplicate_final", {{"case", name}});
        return;
    }
    trace(event, {{"case", name}, {"result", result}});
}

void finishAccounting()
{
    if (!accounting)
        return;
    std::lock_guard lock(accountMutex);
    for (const auto& name : selected)
        if (!terminal.count(name))
        {
            failed = true;
            trace("unresolved", {{"case", name}});
        }
    for (const auto& name : terminal)
        if (!selected.count(name))
        {
            failed = true;
            trace("unselected_final", {{"case", name}});
        }
    trace(
        "accounted",
        {{"selected", selected.size()}, {"final", terminal.size()}, {"failed", failed.load()}});
    accounting = false;
}
void infrastructureFailure()
{
    failed = true;
}
bool infrastructureFailed()
{
    return failed.load();
}
} // namespace SlangTrial
