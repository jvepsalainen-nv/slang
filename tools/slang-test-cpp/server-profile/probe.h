// Windows-only profiling overlay for the pinned native test server.
#pragma once

#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <string>
#include <windows.h>

namespace ServerProfile
{
using Clock = std::chrono::steady_clock;
enum Stage
{
    Protocol,
    Lookup,
    GlobalSession,
    NativeTool,
    CompilerArgs,
    Compile,
    NativeUnit,
    ConvertResult,
    Serialize,
    Write,
    Count
};
inline const char* const names[] = {
    "protocol",
    "lookup",
    "global_session",
    "native_tool_other",
    "compiler_args",
    "compile",
    "native_unit",
    "convert_result",
    "serialize",
    "write"};
inline bool enabled()
{
    static bool value = std::getenv("SLANG_TEST_SERVER_TRACE_DIR") != nullptr;
    return value;
}
inline FILE* logFile()
{
    static FILE* file = []() -> FILE*
    {
        const auto dir = std::getenv("SLANG_TEST_SERVER_TRACE_DIR");
        if (!dir)
            return nullptr;
        FILETIME created{}, exited{}, kernel{}, user{};
        if (!GetProcessTimes(GetCurrentProcess(), &created, &exited, &kernel, &user))
            std::abort();
        const auto ticks = (uint64_t(created.dwHighDateTime) << 32) | created.dwLowDateTime;
        auto path = std::filesystem::u8path(dir) /
                    (std::to_string(GetCurrentProcessId()) + "-" + std::to_string(ticks) + ".tsv");
        auto out = _wfopen(path.c_str(), L"wbx");
        if (!out)
            std::abort();
        std::fprintf(
            out,
            "id\tkind\tunit\tbegin_unix_ns\ttotal_us\tprocess_cpu_us\tencoded_bytes\tsession_"
            "misses\tdll_misses\tparse_before_dispatch_us");
        for (auto name : names)
            std::fprintf(out, "\t%s_us", name);
        std::fputc('\n', out);
        return out;
    }();
    return file;
}
inline uint64_t cpuTicks()
{
    FILETIME creation{}, end{}, kernel{}, user{};
    if (!GetProcessTimes(GetCurrentProcess(), &creation, &end, &kernel, &user))
        std::abort();
    auto ticks = [](FILETIME t) { return (uint64_t(t.dwHighDateTime) << 32) | t.dwLowDateTime; };
    return ticks(kernel) + ticks(user);
}
struct Request;
inline thread_local Request* current = nullptr;
inline thread_local int64_t lastParseUs = 0;
struct ParseClock
{
    Clock::time_point begin = Clock::now();
    ~ParseClock()
    {
        lastParseUs =
            std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - begin).count();
    }
};

struct Request
{
    std::array<int64_t, Count> times{};
    int64_t id = -1;
    std::string kind = "rpc", unit;
    uint64_t bytes = 0, cpuStart = 0;
    int64_t parseUs = 0;
    int sessions = 0, libraries = 0;
    Stage stage = Protocol;
    Clock::time_point begin, previous;
    int64_t unixNs = 0;
    Request()
    {
        if (!enabled())
            return;
        logFile();
        begin = previous = Clock::now();
        unixNs = std::chrono::duration_cast<std::chrono::nanoseconds>(
                     std::chrono::system_clock::now().time_since_epoch())
                     .count();
        cpuStart = cpuTicks();
        parseUs = lastParseUs;
        lastParseUs = 0;
        current = this;
    }
    void change(Stage next)
    {
        const auto now = Clock::now();
        times[stage] +=
            std::chrono::duration_cast<std::chrono::nanoseconds>(now - previous).count();
        previous = now;
        stage = next;
    }
    ~Request()
    {
        if (current != this)
            return;
        change(Protocol);
        const auto total =
            std::chrono::duration_cast<std::chrono::microseconds>(previous - begin).count();
        const auto cpu = (cpuTicks() - cpuStart) / 10;
        current = nullptr;
        FILE* file = logFile();
        std::fprintf(
            file,
            "%lld\t%s\t%s\t%lld\t%lld\t%llu\t%llu\t%d\t%d\t%lld",
            (long long)id,
            kind.c_str(),
            unit.c_str(),
            (long long)unixNs,
            (long long)total,
            (unsigned long long)cpu,
            (unsigned long long)bytes,
            sessions,
            libraries,
            (long long)parseUs);
        for (auto value : times)
            std::fprintf(file, "\t%lld", (long long)(value / 1000));
        std::fputc('\n', file);
        std::fflush(file);
    }
};
struct Scope
{
    Stage saved = Protocol;
    Scope(Stage next)
    {
        if (current)
        {
            saved = current->stage;
            current->change(next);
        }
    }
    ~Scope()
    {
        if (current)
            current->change(saved);
    }
};
template<typename F>
decltype(auto) timed(Stage stage, F&& f)
{
    Scope scope(stage);
    return f();
}
} // namespace ServerProfile
