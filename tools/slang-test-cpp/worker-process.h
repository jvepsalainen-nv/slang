#pragma once

#include <chrono>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>

namespace SlangTrial
{
using Deadline = std::chrono::steady_clock::time_point;
enum class IoStatus
{
    Ok,
    Closed,
    TimedOut,
    Cancelled,
    Error
};

// One instance owns one native server generation and every process it creates.
class WorkerProcess
{
public:
    WorkerProcess();
    ~WorkerProcess();
    bool start(const std::string& executable, std::string& diagnostic);
    IoStatus write(const char* data, size_t size, Deadline deadline);
    IoStatus read(char* data, size_t capacity, size_t& count, Deadline deadline);
    std::string stderrTail();
    void reportStderr();
    std::string exitStatus();
    unsigned long pid() const;
    void closeInput();
    bool finish(Deadline deadline);
    void stop();

private:
    void appendStderr(const char* data, size_t count);
    std::mutex m_stderrMutex;
    std::string m_stderrTail;
    uint64_t m_unreportedBytes = 0;
    struct State;
    std::unique_ptr<State> m_state;
};

} // namespace SlangTrial
