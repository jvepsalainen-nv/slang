#include "worker.h"

#include "artifacts.h"
#include "control.h"
#include "core/slang-test-tool-util.h"
#include "trace.h"
#include "worker-process.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <charconv>
#include <chrono>
#include <cstdio>
#include <memory>
#include <mutex>
#include <thread>
#include <unordered_set>
#include <vector>

using namespace Slang;
extern thread_local int slangTestThreadIndex;

namespace SlangTrial
{
void WorkerProcess::appendStderr(const char* data, size_t count)
{
    std::lock_guard lock(m_stderrMutex);
    m_stderrTail.append(data, count);
    if (m_stderrTail.size() > 4096)
        m_stderrTail.erase(0, m_stderrTail.size() - 4096);
    m_unreportedBytes += count;
}

std::string WorkerProcess::stderrTail()
{
    std::lock_guard lock(m_stderrMutex);
    return m_stderrTail;
}

// Direct native stderr is independent of RPC framing. Identify the worker, since a
// late write from an earlier request can arrive while a different case is running.
void WorkerProcess::reportStderr()
{
    Json message;
    {
        std::lock_guard lock(m_stderrMutex);
        if (!m_unreportedBytes)
            return;
        size_t retained = size_t(std::min<uint64_t>(m_unreportedBytes, m_stderrTail.size()));
        message = {{"pid", pid()}, {"omitted_bytes", m_unreportedBytes - retained},
                   {"text", m_stderrTail.substr(m_stderrTail.size() - retained)}};
        m_unreportedBytes = 0;
    }
    auto line = message.dump(-1, ' ', false, Json::error_handler_t::replace);
    std::fprintf(stderr, "test-server stderr %s\n", line.c_str());
}

namespace
{
constexpr size_t kMaxFrame = 64 * 1024 * 1024;
constexpr size_t kMaxHeader = 8192;
std::atomic_uint64_t nextRequest{0}, nextGeneration{0};

enum class Fault
{
    None,
    Spawn,
    Lost,
    Write,
    Timeout,
    Header,
    Truncated,
    Oversize,
    Reply,
    Stdout,
    Cancelled
};
const char* description(Fault fault)
{
    switch (fault)
    {
    case Fault::Cancelled:
        return "cancelled";
    case Fault::None:
        return "acknowledged";
    case Fault::Spawn:
        return "spawn failure";
    case Fault::Lost:
        return "worker or connection exited";
    case Fault::Write:
        return "request write failed";
    case Fault::Timeout:
        return "deadline expired";
    case Fault::Header:
        return "malformed frame header";
    case Fault::Truncated:
        return "truncated frame";
    case Fault::Oversize:
        return "frame exceeds size limit";
    case Fault::Reply:
        return "invalid or mismatched JSON-RPC result";
    case Fault::Stdout:
        return "unsolicited stdout";
    }
    return "unknown";
}

struct Slot
{
    std::unique_ptr<WorkerProcess> worker;
    uint64_t generation = 0, ordinal = 0;
    std::string previous;
    std::chrono::milliseconds shutdownGrace{30000};
};

std::mutex quarantineMutex;
std::unordered_set<std::string> quarantined;
std::mutex slotsMutex;
std::vector<std::unique_ptr<Slot>> slots;

Slot& currentSlot()
{
    std::lock_guard lock(slotsMutex);
    size_t i = size_t(slangTestThreadIndex);
    if (i >= slots.size())
        slots.resize(i + 1);
    if (!slots[i])
        slots[i] = std::make_unique<Slot>();
    return *slots[i];
}

// A valid final reply commits its case, but the worker still owes the run an orderly
// shutdown. Observe post-reply stdout and the native exit status before releasing its job.
void retire(Slot& slot)
{
    if (!slot.worker)
        return;
    auto& worker = *slot.worker;
    auto start = std::chrono::steady_clock::now();
    auto deadline = start + slot.shutdownGrace;
    auto body =
        Json{
            {"jsonrpc", "2.0"},
            {"id", ++nextRequest},
            {"method", "quit"},
            {"params", Json::object()}}
            .dump();
    auto packet = "Content-Length: " + std::to_string(body.size()) + "\r\n\r\n" + body;
    auto written = worker.write(packet.data(), packet.size(), deadline);
    worker.closeInput();
    std::array<char, 4096> buffer;
    std::string excerpt;
    uint64_t stdoutBytes = 0;
    IoStatus status = IoStatus::TimedOut;
    while (std::chrono::steady_clock::now() < deadline)
    {
        size_t count = 0;
        status = worker.read(buffer.data(), buffer.size(), count, deadline);
        stdoutBytes += count;
        excerpt.append(buffer.data(), std::min(count, size_t(256) - excerpt.size()));
        if (status != IoStatus::Ok || count == 0)
            break;
    }
    bool exited = worker.finish(deadline);
    auto exit = worker.exitStatus();
    Json event = {
        {"pid", worker.pid()},
        {"generation", slot.generation},
        {"ordinal", slot.ordinal},
        {"last_acknowledged_case", slot.previous},
        {"exited_before_deadline", exited},
        {"shutdown_grace_ms", slot.shutdownGrace.count()},
        {"shutdown_elapsed_us",
         std::chrono::duration_cast<std::chrono::microseconds>(
             std::chrono::steady_clock::now() - start)
             .count()},
        {"stdout_bytes", stdoutBytes},
        {"exit", exit}};
    const char* fault = nullptr;
    if (stdoutBytes)
        fault = "unsolicited stdout during shutdown";
    else if (!exited)
        fault = "shutdown deadline expired";
    else if (exit != "0")
        fault = "abnormal exit during shutdown";
    else if (written != IoStatus::Ok || status != IoStatus::Closed)
        fault = "shutdown transport failure";
    if (fault)
    {
        infrastructureFailure();
        event["fault"] = fault;
        event["stdout_excerpt"] = excerpt;
        event["stderr"] = worker.stderrTail();
        trace("shutdown_fault", event);
        std::fprintf(
            stderr,
            "test-server %lu: %s (exit %s, last case %s)\n",
            worker.pid(),
            fault,
            exit.c_str(),
            slot.previous.c_str());
    }
    trace("worker_stop", event);
    slot.worker.reset();
}

struct WireTiming
{
    Deadline start, writeEnd, firstByte, readEnd, decodeEnd;
    size_t readBytes = 0, writeBytes = 0;
    Json fields() const
    {
        auto us = [](Deadline a, Deadline b) -> Json
        {
            if (a == Deadline{} || b == Deadline{})
                return nullptr;
            return std::chrono::duration_cast<std::chrono::microseconds>(b - a).count();
        };
        return {
            {"write_bytes", writeBytes},
            {"read_bytes", readBytes},
            {"write_us", us(start, writeEnd)},
            {"first_byte_after_write_us", us(writeEnd, firstByte)},
            {"read_after_first_byte_us", us(firstByte, readEnd)},
            {"decode_us", us(readEnd, decodeEnd)}};
    }
};

Fault readFrame(
    WorkerProcess& worker,
    Deadline deadline,
    std::string& body,
    std::string& detail,
    WireTiming& timing)
{
    std::array<char, 16384> buf;
    size_t expected = 0;
    bool header = true;
    std::string prefix;
    for (;;)
    {
        if (std::chrono::steady_clock::now() >= deadline)
            return Fault::Timeout;
        size_t count = 0;
        auto status = worker.read(buf.data(), buf.size(), count, deadline);
        if (status == IoStatus::Cancelled)
            return Fault::Cancelled;
        if (status == IoStatus::TimedOut)
            return Fault::Timeout;
        if (status != IoStatus::Ok)
            return header && prefix.empty() ? Fault::Lost : Fault::Truncated;
        if (!timing.readBytes)
            timing.firstByte = std::chrono::steady_clock::now();
        timing.readBytes += count;
        if (header)
        {
            prefix.append(buf.data(), count);
            size_t end = prefix.find("\r\n\r\n");
            if (end == std::string::npos && prefix.size() <= kMaxHeader)
                continue;
            detail = prefix.substr(0, 256);
            constexpr std::string_view key = "Content-Length:";
            if (!prefix.starts_with(key))
                return Fault::Stdout;
            if (end == std::string::npos || end > kMaxHeader)
                return Fault::Header;
            size_t start = prefix.find_first_not_of(" \t", key.size());
            if (start == std::string::npos || start >= end)
                return Fault::Header;
            const char* last = prefix.data() + end;
            auto [ptr, error] = std::from_chars(prefix.data() + start, last, expected);
            if (error == std::errc::result_out_of_range || expected > kMaxFrame)
                return Fault::Oversize;
            if (error != std::errc() || ptr != last || !expected)
                return Fault::Header;
            header = false;
            body.reserve(expected);
            body.assign(prefix, end + 4);
        }
        else
            body.append(buf.data(), count);
        if (body.size() > expected)
            return Fault::Stdout;
        if (body.size() == expected)
            return Fault::None;
    }
}

// Use the same byte-preserving JSON reader as the native coordinator. Diagnostics for
// malformed input can contain bytes which a Unicode-only JSON library rejects.
bool decode(const std::string& body, uint64_t id, ExecuteResult& output, std::string& detail)
{
    // The result schema is shallow. Bound recursive parser depth before processing an
    // untrusted frame, including braces or quotes inside an escaped diagnostic string.
    int depth = 0;
    bool quoted = false, escaped = false;
    for (char c : body)
    {
        if (quoted)
        {
            if (escaped)
                escaped = false;
            else if (c == '\\')
                escaped = true;
            else if (c == '"')
                quoted = false;
        }
        else if (c == '"')
            quoted = true;
        else if ((c == '{' || c == '[') && ++depth > 32)
            return false;
        else if ((c == '}' || c == ']') && --depth < 0)
            return false;
    }
    if (depth || quoted)
        return false;
    SourceManager source;
    source.initialize(nullptr, nullptr);
    DiagnosticSink sink;
    sink.init(&source, nullptr);
    JSONContainer container(&source);
    JSONValue reply;
    if (SLANG_FAILED(JSONRPCUtil::parseJSON(
            UnownedStringSlice(body.data(), body.size()),
            &container,
            &sink,
            reply)) ||
        reply.getKind() != JSONValue::Kind::Object)
        return false;
    auto field = [&](const JSONValue& object, const char* key)
    { return container.findObjectValue(object, container.getKey(UnownedStringSlice(key))); };
    auto responseId = field(reply, "id");
    auto result = field(reply, "result");
    const auto version = field(reply, "jsonrpc");
    if (responseId.getKind() != JSONValue::Kind::Integer ||
        container.asInteger(responseId) != int64_t(id) ||
        result.getKind() != JSONValue::Kind::Object ||
        version.getKind() != JSONValue::Kind::String || container.getString(version) != "2.0" ||
        field(reply, "error").getKind() != JSONValue::Kind::Invalid)
        return false;
    for (auto key : {"returnCode", "result"})
    {
        auto value = field(result, key);
        if (value.getKind() != JSONValue::Kind::Integer)
            return false;
        int64_t number = container.asInteger(value);
        if (number < INT32_MIN || number > INT32_MAX)
            return false;
    }
    for (auto key : {"stdOut", "stdError", "debugLayer"})
        if (field(result, key).getKind() != JSONValue::Kind::String)
            return false;
    auto nativeResult = SlangResult(container.asInteger(field(result, "result")));
    auto returnCode = int(container.asInteger(field(result, "returnCode")));
    if (returnCode != int(TestToolUtil::getReturnCode(nativeResult)))
    {
        detail = "inconsistent test-server result " + std::to_string(nativeResult) +
                 " and returnCode " + std::to_string(returnCode);
        return false;
    }
    output.resultCode = returnCode;
    output.standardOutput = String(container.getString(field(result, "stdOut")));
    output.standardError = String(container.getString(field(result, "stdError")));
    output.debugLayer = String(container.getString(field(result, "debugLayer")));
    return true;
}

Fault exchange(
    WorkerProcess& worker,
    Deadline deadline,
    const std::string& packet,
    uint64_t id,
    ExecuteResult& output,
    std::string& stage,
    std::string& detail,
    WireTiming& timing)
{
    stage = "write";
    timing.writeBytes = packet.size();
    timing.start = std::chrono::steady_clock::now();
    auto status = worker.write(packet.data(), packet.size(), deadline);
    timing.writeEnd = std::chrono::steady_clock::now();
    if (status == IoStatus::Cancelled)
        return Fault::Cancelled;
    if (status == IoStatus::TimedOut)
        return Fault::Timeout;
    if (status != IoStatus::Ok)
        return status == IoStatus::Closed ? Fault::Lost : Fault::Write;
    stage = "read";
    std::string body;
    auto fault = readFrame(worker, deadline, body, detail, timing);
    timing.readEnd = std::chrono::steady_clock::now();
    if (fault != Fault::None)
        return fault;
    stage = "decode";
    detail = body.substr(0, 256);
    bool decoded = decode(body, id, output, detail);
    timing.decodeEnd = std::chrono::steady_clock::now();
    return decoded ? Fault::None : Fault::Reply;
}

SlangResult execute(
    TestContext& context,
    SpawnType mode,
    const char* method,
    Json params,
    ExecuteResult& output)
{
    Slot& slot = currentSlot();
    slot.shutdownGrace = std::min(
        std::chrono::milliseconds(context.connectionTimeOutInMs),
        std::chrono::milliseconds(30000));
    auto* reporter = context.getTestReporter();
    std::string name = reporter->currentTestName().getBuffer();
    {
        std::lock_guard lock(quarantineMutex);
        if (quarantined.count(name))
        {
            trace("quarantined_retry", {{"case", name}});
            reporter->message(
                TestMessageType::RunError,
                "case quarantined after persistent worker failure");
            return SLANG_FAIL;
        }
    }
    if (mode == SpawnType::UseFullyIsolatedTestServer)
        retire(slot);

    for (int replay = 0; replay < 2; ++replay)
    {
        uint64_t id = ++nextRequest;
        auto timeout = std::chrono::milliseconds(context.connectionTimeOutInMs);
        auto deadline = std::chrono::steady_clock::now() + timeout;
        WireTiming timing{};
        Fault fault = Fault::None;
        std::string stage = "spawn", detail;
        if (!slot.worker)
        {
            slot.generation = ++nextGeneration;
            slot.ordinal = 0;
            slot.previous.clear();
            slot.worker = std::make_unique<WorkerProcess>();
            String binary = Path::combine(
                context.exeDirectoryPath,
#if defined(_WIN32)
                "test-server.exe"
#else
                "test-server"
#endif
            );
            const char* overridePath = std::getenv("SLANG_CPP_WORKER");
            if (!slot.worker->start(overridePath ? overridePath : binary.getBuffer(), detail))
                fault = Fault::Spawn;
        }
        Json event = {
            {"case", name},
            {"attempt", context.isRetry ? 2 : 1},
            {"replay", replay},
            {"request", id},
            {"generation", slot.generation},
            {"ordinal", ++slot.ordinal},
            {"pid", slot.worker->pid()},
            {"slot", slangTestThreadIndex},
            {"method", method}};
        std::vector<OutputStamp> before;
        // Multi-tool directives may only forward their declared output to one RPC.
        std::vector<std::string> paths;
        if (params.contains("toolName") && params["toolName"] == "slangc")
        {
            auto& args = params["args"];
            for (size_t i = 0; i + 1 < args.size(); ++i)
                if (args[i] == "-o" &&
                    std::find(
                        artifacts().outputs.begin(),
                        artifacts().outputs.end(),
                        args[i + 1].get<std::string>()) != artifacts().outputs.end())
                    paths.push_back(args[i + 1].get<std::string>());
        }
        if (!inspectOutputs(paths, before))
        {
            infrastructureFailure();
            reporter->message(
                TestMessageType::RunError,
                "unable to inspect declared output before dispatch");
            return SLANG_FAIL;
        }
        if (fault == Fault::None)
        {
            auto body =
                Json{{"jsonrpc", "2.0"}, {"id", id}, {"method", method}, {"params", params}}.dump();
            if (body.size() <= kMaxFrame)
            {
                trace("dispatch", event);
                std::string packet =
                    "Content-Length: " + std::to_string(body.size()) + "\r\n\r\n" + body;
                fault = exchange(*slot.worker, deadline, packet, id, output, stage, detail, timing);
                slot.worker->reportStderr();
                event.update(timing.fields());
            }
            else
                fault = Fault::Oversize;
        }
        if (fault == Fault::None)
        {
            if (output.resultCode == 0 && !verifyOutputs(before, name))
            {
                infrastructureFailure();
                trace("output_error", event);
                reporter->message(
                    TestMessageType::RunError,
                    "worker acknowledged success without a fresh declared output");
                return SLANG_FAIL;
            }
            slot.previous = name;
            trace("ack", event);
            const char* drop = std::getenv("SLANG_CPP_DROP_AFTER_ACK");
            if (drop && name == drop)
            {
                slot.worker.reset();
                trace("injected_loss_after_ack", event);
            }
            return SLANG_OK;
        }
        event.update(Json{
            {"fault", description(fault)},
            {"stage", stage},
            {"detail", detail},
            {"stderr", slot.worker->stderrTail()},
            {"exit", slot.worker->exitStatus()},
            {"last_acknowledged_case", slot.previous}});
        trace("worker_fault", event);
        reporter->messageFormat(
            TestMessageType::RunError,
            "%s",
            event.dump(-1, ' ', false, Json::error_handler_t::replace).c_str());
        slot.worker.reset();
        if (fault == Fault::Cancelled)
            context.stopSchedulingTests.store(true);
        if (fault == Fault::Cancelled || fault == Fault::Timeout || fault == Fault::Write)
            break;
    }
    {
        std::lock_guard lock(quarantineMutex);
        quarantined.insert(name);
    }
    // Drain unrelated cases. A native outer retry cannot turn a persistent transport failure green.
    infrastructureFailure();
    return SLANG_FAIL;
}
} // namespace

SlangResult request(
    TestContext& context,
    SpawnType mode,
    const TestServerProtocol::ExecuteToolTestArgs& args,
    ExecuteResult& output)
{
    auto values = Json::array();
    for (const auto& arg : args.args)
        values.push_back(arg.getBuffer());
    return execute(
        context,
        mode,
        "tool",
        {{"toolName", args.toolName.getBuffer()}, {"args", values}},
        output);
}

SlangResult request(
    TestContext& context,
    SpawnType mode,
    const TestServerProtocol::ExecuteUnitTestArgs& args,
    ExecuteResult& output)
{
    return execute(
        context,
        mode,
        "unitTest",
        {{"moduleName", args.moduleName.getBuffer()},
         {"testName", args.testName.getBuffer()},
         {"enabledApis", args.enabledApis},
         {"enableDebugLayers", args.enableDebugLayers}},
        output);
}

void stopWorkers()
{
    std::lock_guard lock(slotsMutex);
    std::vector<std::thread> retiring;
    for (auto& slot : slots)
        if (slot && slot->worker)
            retiring.emplace_back([p = slot.get()] { retire(*p); });
    for (auto& thread : retiring)
        thread.join();
    slots.clear();
}
} // namespace SlangTrial
