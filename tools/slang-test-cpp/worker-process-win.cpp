#include "control.h"
#include "worker-process.h"

#ifdef _WIN32
#include <algorithm>
#include <array>
#include <atomic>
#include <filesystem>
#include <thread>
#include <vector>
#include <windows.h>

namespace SlangTrial
{
namespace
{
struct Handle
{
    HANDLE value = nullptr;
    Handle() = default;
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
    ~Handle() { reset(); }
    void reset(HANDLE next = nullptr)
    {
        if (value && value != INVALID_HANDLE_VALUE)
            CloseHandle(value);
        value = next;
    }
};

// Anonymous pipes cannot perform overlapped I/O. Only the server endpoint is
// asynchronous. The native tool receives ordinary synchronous standard streams.
bool makePipe(Handle& parent, Handle& child, bool parentWrites)
{
    static std::atomic_uint64_t serial{0};
    std::wstring name = L"\\\\.\\pipe\\slang-test-cpp-" + std::to_wstring(GetCurrentProcessId()) +
                        L"-" + std::to_wstring(++serial);
    parent.reset(CreateNamedPipeW(
        name.c_str(),
        FILE_FLAG_FIRST_PIPE_INSTANCE | FILE_FLAG_OVERLAPPED |
            (parentWrites ? PIPE_ACCESS_OUTBOUND : PIPE_ACCESS_INBOUND),
        PIPE_TYPE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
        1,
        65536,
        65536,
        0,
        nullptr));
    if (parent.value == INVALID_HANDLE_VALUE)
        return false;
    SECURITY_ATTRIBUTES security{sizeof(security), nullptr, TRUE};
    child.reset(CreateFileW(
        name.c_str(),
        parentWrites ? GENERIC_READ : GENERIC_WRITE,
        0,
        &security,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        nullptr));
    return child.value != INVALID_HANDLE_VALUE;
}

IoStatus transfer(
    HANDLE pipe,
    HANDLE event,
    void* data,
    DWORD size,
    DWORD& done,
    Deadline deadline,
    bool writing,
    HANDLE peer = nullptr)
{
    OVERLAPPED operation{};
    operation.hEvent = event;
    ResetEvent(event);
    BOOL ok = writing ? WriteFile(pipe, data, size, &done, &operation)
                      : ReadFile(pipe, data, size, &done, &operation);
    if (!ok && GetLastError() == ERROR_IO_PENDING)
    {
        DWORD wait;
        do
        {
            auto left = std::chrono::ceil<std::chrono::milliseconds>(
                            deadline - std::chrono::steady_clock::now())
                            .count();
            HANDLE handles[]{event, peer};
            wait = WaitForMultipleObjects(
                peer ? 2 : 1,
                handles,
                FALSE,
                DWORD(std::clamp<int64_t>(left, 0, 100)));
        } while (wait == WAIT_TIMEOUT && std::chrono::steady_clock::now() < deadline &&
                 !cancellationRequested());
        if (wait != WAIT_OBJECT_0)
        {
            // The OVERLAPPED structure and data must outlive cancellation completion.
            CancelIoEx(pipe, &operation);
            if (WaitForSingleObject(event, 5000) != WAIT_OBJECT_0)
                std::terminate();
            // A grandchild can retain stdout after the native peer dies. Watch the
            // process as well as the pipe. A completed I/O event takes priority.
            // A stderr read can also complete between its periodic timeout and
            // CancelIoEx. Preserve those bytes before starting another read.
            if ((wait == WAIT_OBJECT_0 + 1 || (!peer && wait == WAIT_TIMEOUT)) &&
                GetOverlappedResult(pipe, &operation, &done, FALSE) && done)
                return IoStatus::Ok;
            if (wait == WAIT_OBJECT_0 + 1)
                return IoStatus::Closed;
            if (cancellationRequested())
                return IoStatus::Cancelled;
            return wait == WAIT_TIMEOUT ? IoStatus::TimedOut : IoStatus::Error;
        }
        ok = GetOverlappedResult(pipe, &operation, &done, FALSE);
    }
    if (ok)
        return done ? IoStatus::Ok : IoStatus::Closed;
    DWORD error = GetLastError();
    return error == ERROR_BROKEN_PIPE || error == ERROR_NO_DATA || error == ERROR_PIPE_NOT_CONNECTED
               ? IoStatus::Closed
               : IoStatus::Error;
}
} // namespace

struct WorkerProcess::State
{
    Handle job, process, input, output, error, event, errorEvent;
    DWORD id = 0;
    std::atomic_bool stopping{false};
    std::thread drain;
};

WorkerProcess::WorkerProcess()
    : m_state(new State)
{
}
WorkerProcess::~WorkerProcess()
{
    stop();
}

bool WorkerProcess::start(const std::string& executable, std::string& diagnostic)
{
    auto& s = *m_state;
    Handle input, output, error;
    auto failed = [&](const char* stage)
    {
        diagnostic = std::string(stage) + " (Win32 " + std::to_string(GetLastError()) + ")";
        return false;
    };
    if (!makePipe(s.input, input, true) || !makePipe(s.output, output, false) ||
        !makePipe(s.error, error, false))
        return failed("create worker pipes");
    s.job.reset(CreateJobObjectW(nullptr, nullptr));
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!s.job.value || !SetInformationJobObject(
                            s.job.value,
                            JobObjectExtendedLimitInformation,
                            &limits,
                            sizeof(limits)))
        return failed("create worker job");
    s.event.reset(CreateEventW(nullptr, TRUE, FALSE, nullptr));
    s.errorEvent.reset(CreateEventW(nullptr, TRUE, FALSE, nullptr));
    if (!s.event.value || !s.errorEvent.value)
        return failed("create I/O events");

    // Install both the job and the exact handle allowlist atomically at process creation.
    // Forced coordinator death is safe even between CreateProcess and the first RPC.
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(nullptr, 2, 0, &size);
    std::vector<unsigned char> storage(size);
    auto attrs = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(storage.data());
    if (!InitializeProcThreadAttributeList(attrs, 2, 0, &size))
        return failed("initialize process attributes");
    HANDLE inherited[]{input.value, output.value, error.value};
    STARTUPINFOEXW si{};
    si.StartupInfo.cb = sizeof(si);
    si.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    si.StartupInfo.hStdInput = input.value;
    si.StartupInfo.hStdOutput = output.value;
    si.StartupInfo.hStdError = error.value;
    si.lpAttributeList = attrs;
    auto path = std::filesystem::u8path(executable).wstring();
    std::wstring command = L"\"" + path + L"\"";
    if (const char* script = std::getenv("SLANG_CPP_WORKER_SCRIPT"))
    {
        auto scriptPath = std::filesystem::u8path(script).wstring();
        if (scriptPath.find(L'"') != std::wstring::npos)
        {
            DeleteProcThreadAttributeList(attrs);
            diagnostic = "invalid worker script path";
            return false;
        }
        command += L" \"" + scriptPath + L"\"";
    }
    command += L" -parent-pid " + std::to_wstring(GetCurrentProcessId());
    if (!std::getenv("SLANG_CPP_WORKER") && !std::getenv("SLANG_CPP_WORKER_SCRIPT"))
        command += L" -blocking-stdin";
    PROCESS_INFORMATION process{};
    bool ok = UpdateProcThreadAttribute(
                  attrs,
                  0,
                  PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                  inherited,
                  sizeof(inherited),
                  nullptr,
                  nullptr) &&
              UpdateProcThreadAttribute(
                  attrs,
                  0,
                  PROC_THREAD_ATTRIBUTE_JOB_LIST,
                  &s.job.value,
                  sizeof(HANDLE),
                  nullptr,
                  nullptr) &&
              CreateProcessW(
                  path.c_str(),
                  command.data(),
                  nullptr,
                  nullptr,
                  TRUE,
                  EXTENDED_STARTUPINFO_PRESENT | CREATE_NO_WINDOW,
                  nullptr,
                  nullptr,
                  &si.StartupInfo,
                  &process);
    if (!ok)
        failed("launch worker");
    DeleteProcThreadAttributeList(attrs);
    if (!ok)
        return false;
    s.process.reset(process.hProcess);
    CloseHandle(process.hThread);
    s.id = process.dwProcessId;
    s.drain = std::thread(
        [this, &s]
        {
            std::array<char, 4096> buf;
            Deadline drainDeadline = Deadline::max();
            for (;;)
            {
                if (s.stopping.load())
                {
                    if (drainDeadline == Deadline::max())
                        drainDeadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
                    DWORD available = 0;
                    if (std::chrono::steady_clock::now() >= drainDeadline ||
                        !PeekNamedPipe(s.error.value, nullptr, 0, nullptr, &available, nullptr) ||
                        available == 0)
                        break;
                }
                DWORD read = 0;
                auto status = transfer(
                    s.error.value,
                    s.errorEvent.value,
                    buf.data(),
                    DWORD(buf.size()),
                    read,
                    std::chrono::steady_clock::now() + std::chrono::seconds(1),
                    false);
                if (status == IoStatus::TimedOut)
                    continue;
                if (status != IoStatus::Ok)
                    break;
                appendStderr(buf.data(), read);
            }
        });
    return true;
}

IoStatus WorkerProcess::write(const char* data, size_t size, Deadline deadline)
{
    while (size)
    {
        if (std::chrono::steady_clock::now() >= deadline)
            return IoStatus::TimedOut;
        DWORD done = 0;
        auto status = transfer(
            m_state->input.value,
            m_state->event.value,
            const_cast<char*>(data),
            DWORD(std::min<size_t>(size, 65536)),
            done,
            deadline,
            true,
            m_state->process.value);
        if (status != IoStatus::Ok)
            return status;
        data += done;
        size -= done;
    }
    return IoStatus::Ok;
}

IoStatus WorkerProcess::read(char* data, size_t capacity, size_t& count, Deadline deadline)
{
    DWORD used = 0;
    auto status = transfer(
        m_state->output.value,
        m_state->event.value,
        data,
        DWORD(capacity),
        used,
        deadline,
        false,
        m_state->process.value);
    count = used;
    return status;
}

unsigned long WorkerProcess::pid() const
{
    return m_state->id;
}

std::string WorkerProcess::exitStatus()
{
    DWORD code;
    if (m_state->process.value)
        WaitForSingleObject(m_state->process.value, 100);
    if (!m_state->process.value || !GetExitCodeProcess(m_state->process.value, &code))
        return "unavailable";
    return code == STILL_ACTIVE ? "running" : std::to_string(code);
}

void WorkerProcess::closeInput()
{
    m_state->input.reset();
}

bool WorkerProcess::finish(Deadline deadline)
{
    auto& s = *m_state;
    auto left =
        std::chrono::ceil<std::chrono::milliseconds>(deadline - std::chrono::steady_clock::now());
    return WaitForSingleObject(s.process.value, DWORD(std::max<int64_t>(0, left.count()))) ==
           WAIT_OBJECT_0;
}

void WorkerProcess::stop()
{
    auto& s = *m_state;
    s.input.reset();
    s.job.reset();
    if (s.process.value && WaitForSingleObject(s.process.value, 5000) != WAIT_OBJECT_0)
        std::terminate();
    s.stopping = true;
    if (s.drain.joinable())
        s.drain.join();
    reportStderr();
    s.process.reset();
}
} // namespace SlangTrial
#endif
