#include "control.h"
#include "worker-process.h"

#ifdef __linux__
#include <algorithm>
#include <array>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <poll.h>
#include <spawn.h>
#include <sys/prctl.h>
#include <sys/signalfd.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
#include <vector>

extern char** environ;
namespace SlangTrial
{
namespace
{
struct Pipe
{
    int fd[2] = {-1, -1};
    ~Pipe()
    {
        for (int end : fd)
            if (end >= 0)
                close(end);
    }
    int take(int i)
    {
        int value = fd[i];
        fd[i] = -1;
        return value;
    }
};
int remaining(Deadline deadline)
{
    auto ms =
        std::chrono::ceil<std::chrono::milliseconds>(deadline - std::chrono::steady_clock::now());
    return int(std::clamp<int64_t>(ms.count(), 0, INT32_MAX));
}
int checkedPoll(pollfd* fds, nfds_t count, Deadline deadline)
{
    int ready;
    do
        ready = poll(fds, count, remaining(deadline));
    while (ready < 0 && errno == EINTR && remaining(deadline));
    return ready;
}
} // namespace

// This process has a separate lifetime from the worker process group. It monitors both
// the coordinator and the worker and reaps grandchildren orphaned by a crashing worker.
int runWorkerGuardian(const char* executable, const char* ownerText)
{
    pid_t owner = pid_t(std::strtol(ownerText, nullptr, 10));
    sigset_t mask, empty;
    sigemptyset(&mask);
    sigemptyset(&empty);
    sigaddset(&mask, SIGTERM);
    sigaddset(&mask, SIGCHLD);
    if (sigprocmask(SIG_BLOCK, &mask, nullptr) ||
        prctl(PR_SET_CHILD_SUBREAPER, 1) || getppid() != owner)
        return 125;
    int wake = signalfd(-1, &mask, SFD_CLOEXEC);
    if (wake < 0 || fcntl(3, F_SETFD, FD_CLOEXEC) < 0)
        return 125;
    // A worker-pool thread can exit before the coordinator retires its servers.
    // PR_SET_PDEATHSIG observes that creating thread. Watch the process itself.
    int ownerFd = -1;
#ifdef SYS_pidfd_open
    ownerFd = int(syscall(SYS_pidfd_open, owner, 0));
#endif
    if (getppid() != owner)
        return 125;
    posix_spawnattr_t attr;
    posix_spawnattr_init(&attr);
    posix_spawnattr_setsigmask(&attr, &empty);
    posix_spawnattr_setpgroup(&attr, 0);
    posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETPGROUP);
    std::vector<char*> args{const_cast<char*>(executable)};
    if (char* script = std::getenv("SLANG_CPP_WORKER_SCRIPT"))
        args.push_back(script);
    args.insert(
        args.end(),
        {const_cast<char*>("-parent-pid"), const_cast<char*>(ownerText), nullptr});
    pid_t child = -1;
    int error = posix_spawn(&child, executable, nullptr, &attr, args.data(), environ);
    posix_spawnattr_destroy(&attr);
    int statusMessage = error ? -error : child;
    bool reported = ::write(3, &statusMessage, sizeof(statusMessage)) == sizeof(statusMessage);
    close(3);
    close(STDIN_FILENO);
    close(STDOUT_FILENO);
    close(STDERR_FILENO);
    if (error)
        return 127;
    int status = 0;
    bool exited = false;
    while (reported && getppid() == owner)
    {
        if (waitpid(child, &status, WNOHANG) == child)
        {
            exited = true;
            break;
        }
        pollfd events[] = {{wake, POLLIN, 0}, {ownerFd, POLLIN, 0}};
        int count;
        do
            count = poll(events, 2, ownerFd >= 0 ? -1 : 100);
        while (count < 0 && errno == EINTR);
        if (count < 0 || events[1].revents)
            break;
        if (!events[0].revents)
            continue;
        signalfd_siginfo signal{};
        if (::read(wake, &signal, sizeof(signal)) != sizeof(signal) || signal.ssi_signo == SIGTERM)
            break;
    }
    // While unreaped, the worker still owns its PID. After reaping the leader
    // use our adopted children below, since the original PGID can be reused.
    if (!exited)
        kill(-child, SIGKILL);
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(3);
    for (;;)
    {
        int unused;
        pid_t reaped = waitpid(-1, &unused, WNOHANG);
        if (reaped < 0 && errno == ECHILD)
            break;
        if (reaped < 0 && errno != EINTR)
            return 125;
        if (std::chrono::steady_clock::now() >= deadline)
            return 125;
        if (!reaped)
        {
            // A tool may start a new session. Once orphaned, it is our direct child
            // even though it no longer belongs to the original worker process group.
            if (FILE* children = std::fopen("/proc/thread-self/children", "r"))
            {
                int pid;
                while (std::fscanf(children, "%d", &pid) == 1)
                    kill(pid, SIGKILL);
                std::fclose(children);
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
    }
    if (exited && WIFSIGNALED(status))
    {
        int sig = WTERMSIG(status);
        signal(sig, SIG_DFL);
        sigset_t one;
        sigemptyset(&one);
        sigaddset(&one, sig);
        sigprocmask(SIG_UNBLOCK, &one, nullptr);
        raise(sig);
    }
    return exited && WIFEXITED(status) ? WEXITSTATUS(status) : 125;
}

struct WorkerProcess::State
{
    int input = -1, output = -1, error = -1;
    pid_t guardian = -1, worker = -1;
    int status = 0;
    bool reaped = false;
    WorkerProcess& owner;
    explicit State(WorkerProcess& owner)
        : owner(owner)
    {}
    bool drain()
    {
        char buf[4096];
        ssize_t used;
        do
            used = ::read(error, buf, sizeof(buf));
        while (used < 0 && errno == EINTR);
        if (used > 0)
        {
            owner.appendStderr(buf, size_t(used));
        }
        else if (!used)
        {
            close(error);
            error = -1;
        }
        return used > 0;
    }
    IoStatus ready(int fd, short events, Deadline deadline)
    {
        while (remaining(deadline))
        {
            pollfd fds[] = {{fd, events, 0}, {error, POLLIN, 0}};
            if (cancellationRequested())
                return IoStatus::Cancelled;
            int rc = checkedPoll(
                fds,
                2,
                std::min(
                    deadline,
                    std::chrono::steady_clock::now() + std::chrono::milliseconds(100)));
            if (rc < 0)
                return IoStatus::Error;
            if (!rc)
                continue;
            if (fds[1].revents)
                drain();
            if (fds[0].revents)
                return IoStatus::Ok;
        }
        return IoStatus::TimedOut;
    }
    void reap()
    {
        if (!reaped && guardian > 0)
            reaped = waitpid(guardian, &status, WNOHANG) == guardian;
    }
};
WorkerProcess::WorkerProcess()
    : m_state(new State(*this))
{
}
WorkerProcess::~WorkerProcess()
{
    stop();
}

bool WorkerProcess::start(const std::string& executable, std::string& diagnostic)
{
    auto& s = *m_state;
    Pipe in, out, err, hello;
    if (pipe2(in.fd, O_CLOEXEC) || pipe2(out.fd, O_CLOEXEC) || pipe2(err.fd, O_CLOEXEC) ||
        pipe2(hello.fd, O_CLOEXEC))
    {
        diagnostic = strerror(errno);
        return false;
    }
    posix_spawn_file_actions_t actions;
    posix_spawn_file_actions_init(&actions);
    posix_spawn_file_actions_adddup2(&actions, in.fd[0], 0);
    posix_spawn_file_actions_adddup2(&actions, out.fd[1], 1);
    posix_spawn_file_actions_adddup2(&actions, err.fd[1], 2);
    posix_spawn_file_actions_adddup2(&actions, hello.fd[1], 3);
    std::string owner = std::to_string(getpid());
    char* args[] = {
        const_cast<char*>("/proc/self/exe"),
        const_cast<char*>("--worker-guardian"),
        const_cast<char*>(executable.c_str()),
        owner.data(),
        nullptr};
    int error = posix_spawn(&s.guardian, "/proc/self/exe", &actions, nullptr, args, environ);
    posix_spawn_file_actions_destroy(&actions);
    if (error)
    {
        diagnostic = strerror(error);
        return false;
    }
    close(hello.take(1));
    pollfd handshake{hello.fd[0], POLLIN, 0};
    auto limit = std::chrono::steady_clock::now() + std::chrono::seconds(5);
    int child = 0;
    if (checkedPoll(&handshake, 1, limit) != 1 ||
        ::read(hello.fd[0], &child, sizeof(child)) != sizeof(child) || child <= 0)
    {
        diagnostic = child < 0 ? strerror(-child) : "worker guardian startup failed";
        return false;
    }
    s.worker = child;
    s.input = in.take(1);
    s.output = out.take(0);
    s.error = err.take(0);
    for (int fd : {s.input, s.output, s.error})
        if (fcntl(fd, F_SETFL, O_NONBLOCK) < 0)
        {
            diagnostic = strerror(errno);
            return false;
        }
    return true;
}

IoStatus WorkerProcess::write(const char* data, size_t size, Deadline deadline)
{
    while (size)
    {
        auto ready = m_state->ready(m_state->input, POLLOUT, deadline);
        if (ready != IoStatus::Ok)
            return ready;
        ssize_t count = ::write(m_state->input, data, size);
        if (count < 0 && (errno == EAGAIN || errno == EINTR))
            continue;
        if (count <= 0)
            return errno == EPIPE ? IoStatus::Closed : IoStatus::Error;
        data += count;
        size -= size_t(count);
    }
    return IoStatus::Ok;
}

IoStatus WorkerProcess::read(char* data, size_t size, size_t& count, Deadline deadline)
{
    count = 0;
    for (;;)
    {
        auto ready = m_state->ready(m_state->output, POLLIN, deadline);
        if (ready != IoStatus::Ok)
            return ready;
        ssize_t used = ::read(m_state->output, data, size);
        if (used < 0 && (errno == EAGAIN || errno == EINTR))
            continue;
        if (used <= 0)
            return used == 0 ? IoStatus::Closed : IoStatus::Error;
        count = size_t(used);
        return IoStatus::Ok;
    }
}

unsigned long WorkerProcess::pid() const
{
    return m_state->worker > 0 ? m_state->worker : 0;
}

std::string WorkerProcess::exitStatus()
{
    auto& s = *m_state;
    s.reap();
    if (!s.reaped)
        return "running or exiting";
    return WIFSIGNALED(s.status) ? "signal " + std::to_string(WTERMSIG(s.status))
                                 : std::to_string(WEXITSTATUS(s.status));
}

void WorkerProcess::closeInput()
{
    auto& s = *m_state;
    if (s.input >= 0)
    {
        close(s.input);
        s.input = -1;
    }
}

bool WorkerProcess::finish(Deadline deadline)
{
    auto& s = *m_state;
    do
    {
        if (s.error >= 0)
            s.drain();
        s.reap();
        if (s.reaped)
            return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    } while (remaining(deadline));
    return false;
}

void WorkerProcess::stop()
{
    auto& s = *m_state;
    if (s.guardian > 0 && !s.reaped)
    {
        kill(s.guardian, SIGTERM);
        auto limit = std::chrono::steady_clock::now() + std::chrono::seconds(5);
        while (!s.reaped && remaining(limit))
        {
            s.reap();
            if (!s.reaped)
                std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
        if (!s.reaped)
        {
            if (s.worker > 0)
                kill(-s.worker, SIGKILL);
            kill(s.guardian, SIGKILL);
            std::terminate();
        }
    }
    // The guardian has reaped the tree. Empty the remaining kernel buffer before
    // closing it, including bytes written after the final RPC acknowledgement.
    auto drainDeadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
    while (s.error >= 0 && std::chrono::steady_clock::now() < drainDeadline)
    {
        pollfd pipe{s.error, POLLIN, 0};
        int ready = poll(&pipe, 1, 0);
        if (ready < 0 && errno == EINTR)
            continue;
        if (ready <= 0 || !s.drain())
            break;
    }
    reportStderr();
    for (int* fd : {&s.input, &s.output, &s.error})
        if (*fd >= 0)
        {
            close(*fd);
            *fd = -1;
        }
}
} // namespace SlangTrial
#endif
