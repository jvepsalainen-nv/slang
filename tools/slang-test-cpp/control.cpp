#include "control.h"

#include <atomic>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>

#ifdef _WIN32
#include <windows.h>
#endif

namespace SlangTrial
{
namespace
{
static_assert(std::atomic<bool>::is_always_lock_free);
std::atomic_bool interrupted{false};
const char* cancelFile = nullptr;
void signalHandler(int)
{
    interrupted = 1;
}
#ifdef _WIN32
BOOL WINAPI consoleHandler(DWORD event)
{
    if (event != CTRL_C_EVENT && event != CTRL_BREAK_EVENT)
        return FALSE;
    interrupted = 1;
    return TRUE;
}
#endif
} // namespace
bool configureCommandLine(int& argc, char** argv)
{
    struct Option
    {
        const char* name;
        const char* variable;
    };
    const Option options[] = {
        {"--cpp-schedule", "SLANG_CPP_SCHEDULE"},
        {"--cpp-history", "SLANG_CPP_HISTORY"},
        {"--cpp-device-permits", "SLANG_CPP_DEVICE_PERMITS"},
        {"--cpp-events", "SLANG_CPP_EVENTS"},
        {"--cpp-worker", "SLANG_CPP_WORKER"},
        {"--cpp-worker-script", "SLANG_CPP_WORKER_SCRIPT"},
        {"--cpp-cancel-file", "SLANG_CPP_CANCEL_FILE"}};
    int used = 1;
    for (int i = 1; i < argc; ++i)
    {
        const Option* selected = nullptr;
        for (const auto& option : options)
            if (std::strcmp(argv[i], option.name) == 0)
                selected = &option;
        if (!selected)
        {
            argv[used++] = argv[i];
            continue;
        }
        if (++i == argc)
        {
            std::fprintf(stderr, "%s requires a value\n", selected->name);
            return false;
        }
#ifdef _WIN32
        if (_putenv_s(selected->variable, argv[i]) != 0)
#else
        if (setenv(selected->variable, argv[i], 1) != 0)
#endif
            return false;
    }
    argc = used;
    argv[used] = nullptr;
    return initializeSupervisor();
}

bool initializeSupervisor()
{
    cancelFile = std::getenv("SLANG_CPP_CANCEL_FILE");
#ifdef _WIN32
    // Native expectation handlers and capability probes can launch helpers outside an RPC
    // worker. The coordinator holds the sole non-inheritable handle for this outer job.
    // Kernel handle rundown also tears down that tree after forced coordinator death.
    HANDLE job = CreateJobObjectW(nullptr, nullptr);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!job ||
        !SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits)) ||
        !AssignProcessToJobObject(job, GetCurrentProcess()))
    {
        std::fprintf(stderr, "cannot own coordinator descendants (Win32 %lu)\n", GetLastError());
        if (job)
            CloseHandle(job);
        return false;
    }
    return SetConsoleCtrlHandler(consoleHandler, TRUE);
#else
    std::signal(SIGINT, signalHandler);
    std::signal(SIGTERM, signalHandler);
    return true;
#endif
}
bool cancellationRequested()
{
    if (interrupted)
        return true;
    if (cancelFile)
    {
        std::error_code error;
        if (std::filesystem::exists(std::filesystem::u8path(cancelFile), error) || error)
            interrupted = 1;
    }
    return interrupted != 0;
}
} // namespace SlangTrial
