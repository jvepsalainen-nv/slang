# Native test-server responsiveness on Windows

A warm native UTF-8 unit request took a median 15.45 ms with the diagnostic server's normal polling behavior and 0.070 ms when its idle stdin read waited for pipe input. Both settings used the same executable, JSON-RPC framing, compiler session and unit DLL. The stock executable measured 15.38 ms. Elapsed time starts immediately before writing the request and ends after reading its validated reply. Each cell has 60 exchanges on the same eight physical cores across three rotated repetitions. [Raw exchanges and protocol checks](pipe-protocol.json) · [Executable identities](build.json)

| Idle interval before sending | Stock median / p95 | Diagnostic polling median / p95 | Diagnostic wakeup median / p95 |
|---|---:|---:|---:|
| Immediate | 15.38 / 16.30 ms | 15.45 / 17.02 ms | 0.070 / 0.206 ms |
| 2 ms | 13.33 / 14.04 ms | 13.31 / 14.73 ms | 0.105 / 0.317 ms |
| 35 ms | 11.67 / 14.38 ms | 11.65 / 15.74 ms | 0.168 / 0.377 ms |

The native Windows stream calls `PeekNamedPipe` and returns zero bytes when input is unavailable. The framing loop yields and then sleeps with exponential backoff up to 32 ms. A fast request can arrive while the server is sleeping. The diagnostic variant arms one blocking read at the point where a dedicated, indefinitely waiting stdin connection needs more bytes. The coordinator retains ownership of deadlines and process termination. Two requests in one write, fragmented frames, a bad method followed by a valid call, EOF after a complete final request and EOF inside an incomplete frame all preserved the stock protocol behavior. [Implementation and reproduction](../../../slang-test-cpp-review/server-profile/README.md)

The native server already caches its global compiler session, loaded tool libraries and unit modules. One native call runs per process. The unit reporter and tool output writers are mutable shared state. Concurrent calls in the same process would require a separate isolation design. The pipe change can be evaluated independently with either coordinator.

## Validation with the production manifest

The first diagnostic overlay omitted the native executable's Windows application manifest. Its generated-suite run exposed the omission in the embedded-manifest unit. A fresh overlay includes the production manifest. Both coordinators passed the real manifest test before the new executable entered the experiment. Sixty immediate exchanges per condition gave medians of 15.86 ms on stock, 15.79 ms on diagnostic polling, and 0.083 ms on diagnostic blocking input. [Verified build](verified/build.json) · [Raw protocol checks](verified/pipe-protocol.json)

With this corrected server, one full generated-suite pair used 80.11 s on the stock coordinator with polling and 69.17 s with blocking input. The first prototype took 69.41 s and 68.31 s respectively. All four runs agreed with the authoritative stock run on all 6,880 final verdicts. The stock polling arm retried lockFileSync and the stock blocking arm retried replayContextLoadLatestReplay. Both passed on retry. Both prototype arms matched the original stock run on every first and final verdict. These diagnostic comparisons use the same instrumented native server on each side.

## Completed pipe comparison

The 32 local runs used eight workers on the same eight physical performance cores. The prototype in this diagnostic is the first coordinator build. The primary Windows trial uses the original Release server and the later hardened coordinator. Full suites have one pair per coordinator. The smaller controls have three pairs, with medians shown below. [Results, per-case differences and native stage measurements](paired/summary.json)

The per-run archives contain the native event files, commands, console logs and whole-tree samples. Each archive has a SHA-256 index of its files. [Raw measurement archives](paired/index.json)

| Workload | Coordinator | Polling s | Blocking read s | Median paired time ratio |
|---|---|---:|---:|---:|
| Default | Stock | 424.21 | 407.89 | 0.962 |
| Default | First prototype | 363.55 | 359.83 | 0.990 |
| Generated | Stock | 80.11 | 69.17 | 0.864 |
| Generated | First prototype | 69.41 | 68.31 | 0.984 |
| Compiler-only | Stock | 33.30 | 22.56 | 0.677 |
| Compiler-only | First prototype | 26.06 | 19.74 | 0.772 |
| Mixed | Stock | 9.42 | 8.40 | 0.892 |
| Mixed | First prototype | 6.95 | 6.99 | 1.002 |

Every poll-versus-blocking pair selected the same cases and agreed on final verdicts. The compiler-only and mixed pairs also agreed on every first attempt. On default, the two stock runs matched on first attempts. In the prototype pair, `lockFileSync` failed once under polling and passed on retry. The two generated stock first-attempt differences are listed above. All 32 jobs had zero descendants after external cleanup.

On default, the prototype's median interval from finishing a request write to the reused server entering the call fell from **1.105 ms to 0.036 ms**. Its p95 fell from **12.666 ms to 0.063 ms**. The polling run recorded 2,176 cumulative worker-seconds inside native tool execution outside the separately timed compiler and unit stages. Its JSON serialization, result conversion and reply writes totaled 1.15 worker-seconds. A targeted change to the idle read is worth evaluating in stock. Replacing the JSON-RPC framing or adopting libuv across both processes would require separate evidence of benefit beyond that change. [Per-process evidence and join method](../../../slang-test-cpp-review/server-profile/README.md)

## Device work in selected CUDA cases

Nine CUDA-labeled cases accounted for the longest individual overlapping requests in seconds 250–255 of the first prototype trace. A diagnostic replay selected their source files with the CUDA API, eight slots and eight physical cores. The traced and control invocations each passed all ten selected case IDs and exited zero. CUPTI driver and device timestamps joined to nine acknowledged CUDA cases in eight worker processes. Every process confirmed a successful flush with no reported lost records. The additional diagnostic server hook flushes CUPTI before native driver teardown. [Per-case timings](cuda/summary.json) · [Raw process and device timelines](cuda/capture.zip)

Each case spent 12–23 ms inside explicit driver synchronization calls and 16–39 ms in module-load calls. The sum of observed device kernel durations was about 0.075 ms per case, including NVIDIA internal kernels. The test shader computeMain itself ran for 1.0–1.4 microseconds. The matching coordinator request spans ranged from 362 to 1,116 ms. API durations can overlap other work and each other across workers. The diagnostic replay took 3.46 s versus 1.73 s with CUPTI disabled. These measurements identify work inside these cases. Inferring the idle fraction of the full uninstrumented suite from them would require a workload-matched capture.

## Bytes outside the JSON-RPC response

Sending one unit request followed by quit directly to the original, unmodified Release server reproduced two protocol violations without either test coordinator. ValidateWithDownstreamCompiler printed 2,571 bytes of SPIR-V disassembly before its valid response. obfuscationWithSeparateDebug printed 138 bytes after its valid response. Both units reported success and both servers exited zero. The UTF-8 unit control returned a single valid response with zero extra bytes. The process binding must reserve stdout for framed protocol traffic throughout the plugin lifetime. [Exact wire bytes](raw-stdout/) · [Direct reproduction script](../../../slang-test-cpp-review/server-profile/shutdown_output.py)

The two outputs have different producers in the pinned source.

- `obfuscationWithSeparateDebug` prints the stripped size, debug size and build identifier to C stdout on its successful path. The three format strings match the three captured lines. The unit reporter can retain this information as diagnostics. Buffered output can arrive at process exit, so the last acknowledged case in a full-suite fault record identifies the last reply and can differ from the unit that printed the text. [Unit print sites](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-unit-test/unit-test-obfuscation-with-debug.cpp#L294-L314) · [Captured response and tail](raw-stdout/obfuscationWithSeparateDebug.stdout)
- `ValidateWithDownstreamCompiler` deliberately compiles invalid SPIR-V and checks for rejection. The captured stderr diagnoses the invalid `OpConvertSToF` from that test. On validator rejection, the compiler calls `disassemble`, whose glslang entry point prints the disassembly to C stdout. The library already exposes `disassembleWithResult`. Returning that text through the compiler diagnostic sink would preserve the listing for API clients and keep it inside the native result. [Negative unit case](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-unit-test/unit-test-validate-with-downstream-compiler.cpp#L263-L277) · [Validation failure path](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/source/slang/slang-emit.cpp#L3806-L3815) · [Stdout writer and string-returning API](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/source/slang-glslang/slang-glslang.cpp#L194-L269) · [Captured stderr](raw-stdout/ValidateWithDownstreamCompiler.stderr)
