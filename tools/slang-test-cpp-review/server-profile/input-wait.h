// Diagnostic intervals on the dedicated native server's stdin, outside the RPC stream.
#pragma once
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <windows.h>

namespace ServerProfile
{
inline const void* inputTraceConnection = nullptr;
inline FILE* inputWaitLog()
{
    static FILE* file = []() -> FILE*
    {
        const auto* dir = std::getenv("SLANG_TEST_INPUT_WAIT_DIR");
        if (!dir)
            return nullptr;
        FILETIME created{}, exit{}, kernel{}, user{};
        if (!GetProcessTimes(GetCurrentProcess(), &created, &exit, &kernel, &user))
            std::abort();
        const auto ticks = (uint64_t(created.dwHighDateTime) << 32) | created.dwLowDateTime;
        const auto path = std::filesystem::u8path(dir) /
                          (std::to_string(GetCurrentProcessId()) + "-" + std::to_string(ticks) + ".csv");
        auto* out = _wfopen(path.c_str(), L"wbx");
        if (!out)
            std::abort();
        std::fputs("start_ns,end_ns,requested_ms\n", out);
        return out;
    }();
    return file;
}
struct InputWait
{
    static int64_t now()
    {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(
                   std::chrono::system_clock::now().time_since_epoch()).count();
    }
    explicit InputWait(int delay)
        : requested(delay), file(inputWaitLog()), start(file ? now() : 0)
    {}
    ~InputWait()
    {
        if (file)
            std::fprintf(file, "%lld,%lld,%d\n", (long long)start, (long long)now(), requested);
    }
    int requested; // -1 is an armed blocking pipe read, positive values are poll backoff.
    FILE* file;
    int64_t start;
};
} // namespace ServerProfile
