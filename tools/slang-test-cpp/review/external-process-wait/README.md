# CPU spent waiting for external compiler processes on Windows

The Windows port's coordinator spent 25.81–26.75 CPU-seconds inside the external-child output loop while running four Debug compiler tests. In the same executable, waiting on the child process handle for up to one millisecond after an empty read reduced measured CPU time inside that loop to 0–0.016 s. Both streams were still drained after process exit. The two paired wall-time changes were 29.17 → 26.06 s and 27.63 → 27.32 s. The CPU saving was consistent. The wall-time benefit varied across the two repetitions.

| Run order | Wait after empty read | Elapsed s | Coordinator CPU-s | Tree CPU-s | Calls instrumented | Empty polls | CPU-s in output loop |
|---|---|---:|---:|---:|---:|---:|---:|
| 1 | Frozen port | 28.76 | 29.80 | 63.94 | — | — | — |
| 2 | Yield | 29.17 | 30.31 | 63.94 | 9 | 8,153,843 | 26.750 |
| 3 | Timed wait | 26.06 | 3.47 | 36.22 | 9 | 1,530 | 0.000 |
| 4 | Timed wait | 27.32 | 3.39 | 36.39 | 9 | 1,523 | 0.016 |
| 5 | Yield | 27.63 | 29.30 | 64.45 | 9 | 7,842,425 | 25.813 |
| 6 | Frozen port | 27.90 | 30.56 | 65.09 | — | — | — |

The timed runs used four physical performance cores and four test servers. Each ran the `string-passing`, `gfx-smoke`, `type-prelude` and `cpp-compile` cases from a fresh fixture and private SDK. All four passed on their first attempt in every run. The four output files matched byte-for-byte, all three retained executables matched after the PE comparison, and all six process trees exited without surviving descendants. The loop measurements sum Windows `GetThreadTimes` CPU deltas for the calling threads and have finite counter resolution. [Per-run results and binary identities](results.json) · [Native outputs, executables, scheduler events, build commands and cleanup records](native-controls.zip)

## Why these cases

At 1,050 s in the ported four-core Debug default-suite trace, two lanes had admitted `string-passing.slang` and `gfx-smoke.slang` while two other lanes had outstanding neural CUDA requests. At 2,430 s, two lanes had admitted `cpp-compile.cpp` and `type-prelude.slang`. Across that entire run, recorded reply decoding took about 3.25 s for 164.57 MiB of native replies. The coordinator used 1,476.48 CPU-seconds. The four-case experiment isolates this cost. The full-suite timings include overlapping compiler, native-worker and GPU work. [Four-core Debug events and process counters](../stock-ports-default-core-sweep/debug-default-4c-4s-scheduled.zip)

The native `EXECUTABLE` handler selects `UseExe` for the compiler when the enclosing suite uses test servers. The coordinator launches a subprocess and drains its stdout and stderr. The common output loop calls `Process::sleepCurrentThread(0)` when the captured byte counts do not grow. On Windows this calls `Sleep(0)`, allowing the thread to poll again immediately. The diagnostic changes that branch to `process->waitForTermination(1)` when selected. Both modes use the same test-server, compiler, RPC framing, scheduling policy and retry settings. [Executable handler](https://github.com/jvepsalainen-nv/slang/blob/d1e043f56df51cbc5b8d574eaf590c74e8326f26/tools/slang-test/slang-test-main.cpp) · [Process output loop](https://github.com/jvepsalainen-nv/slang/blob/d1e043f56df51cbc5b8d574eaf590c74e8326f26/source/core/slang-process-util.cpp) · [Windows process wait](https://github.com/jvepsalainen-nv/slang/blob/d1e043f56df51cbc5b8d574eaf590c74e8326f26/source/core/windows/slang-win-process.cpp)

## Reproduction

After building the four stock ports and staging the Debug four-core full-suite arm, run this from the review checkout. The helper links the diagnostic coordinator in a separate evidence directory. Every measurement acquires the workstation experiment lock. [Native build and control driver](../../../slang-test-cpp-review/external_process_wait.py)

```powershell
$out = '../output/cpp-runner'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
python -B tools/slang-test-cpp-review/external_process_wait.py "$out/stock-ports-default-core-sweep" "$out/stock-ports" "$out/rollout-corrections" $harness
```

## Output and failure checks

The frozen runner and both diagnostic modes each retained all 524,747 stdout bytes and 524,747 stderr bytes after line-ending normalization. The child alternated writes larger than the pipe buffer, closed stderr, wrote a delayed stdout marker and exited with code 17. A separate silent child returned 23 against an expectation of 0. All three runners reported that test failure, returned exit 1 and left zero descendants. [Histories and output hashes](output-control.json) · [Native outputs and process records](output-control.zip) · [Reproduction driver](../../../slang-test-cpp-review/external_wait_output.py)

[Full local Debug CPU CI selection with the same wait switch](debug-cpu/README.md)
