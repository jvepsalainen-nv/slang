# Default-suite comparison of stock, the independent prototype and the port

[Measured runtimes, CPU use, peak memory and native workload comparisons](measurements.md)

In the matched Release eight-core runs, the port finished 77.77 s earlier than stock while consuming 17.39 fewer CPU-seconds across the process tree. At four cores, stock and the independent prototype had matching case histories. The prototype finished 3.95 s earlier while consuming 399.08 more CPU-seconds. Its coordinator accounted for 195.19 of those additional CPU-seconds and its descendants for 203.89. The higher four-core utilization therefore yielded little elapsed-time improvement in this pair. The totals include the scheduled runners’ event logging. They cannot attribute the extra CPU time to a particular function.

| Release cores / servers | CPU-seconds | Stock | Independent prototype | Port |
|---|---|---:|---:|---:|
| 4 / 4 | Coordinator | 125.72 | 320.91 | 314.70 |
| 4 / 4 | All descendants | 2,080.58 | 2,284.47 | 2,296.70 |
| 8 / 8 | Coordinator | 101.08 | 83.25 | 80.45 |
| 8 / 8 | All descendants | 2,145.12 | 2,154.72 | 2,148.36 |

Each arm’s `run.json` records coordinator CPU time with Windows `GetProcessTimes`. Descendant time is the Job Object’s total user and kernel CPU time less the coordinator’s CPU time. Each configuration has one timing per runner. [Four-core stock](release-default-4c-4s-stock.zip) · [Prototype](release-default-4c-4s-prototype.zip) · [Port](release-default-4c-4s-scheduled.zip) · [Eight-core stock](release-default-8c-8s-stock.zip) · [Prototype](release-default-8c-8s-prototype.zip) · [Port](release-default-8c-8s-scheduled.zip)

At four physical cores in Release, the port needed one extra native unit-test attempt. In `coreDebugBridgeHandlesConcurrentMessages`, the first invocation returned a failure after 20.637 ms. Both assertions reported an empty debug callback. The test starts four writer threads, opens a scoped callback, then yields up to 100,000 times waiting for a message. It checks the buffer and closes the callback before joining the writers. That ordering allows the check to run before a writer delivers a message. The recorded trace does not show the ordering of those individual threads. The port’s outer retry passed in 1.977 ms, with a different worker PID. Both requests received ordinary RPC acknowledgements, with zero transport replays. Stock and the independent prototype passed on the first attempt. All three produced 233 final failures, but the port’s run included the extra attempt. [Pinned unit-test source](https://github.com/jvepsalainen-nv/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/gfx-unit-test/scoped-core-debug-callback-test.cpp#L244) · [Port log and dispatch events](release-default-4c-4s-scheduled.zip) · [Case comparisons](release-4c-4s-comparisons.zip)

The Release 8/8 comparison matched all 21,892 case histories, all 142 recordings, and every audited executable. The prototype and port issued the same 21,278 native requests in the same order within each case. The first fixture audit left eight ray-tracing module caches unresolved on each comparison with stock. A subsequent byte-level RIFF check verified every affected standard-library source and reconstructed every chunk after relocating the staged SDK paths. All eight modules then matched on both comparisons. The original fixture inventories remain downloadable. [Per-module dependency hashes and normalized module hashes](module-audit/release-8c-8s.json)

At 16 cores in Release, stock failed `tests/cpu-program/odd-sized-buffer-init.slang (llvm)` after reporting permission denied while opening its per-case output. The stock file was empty. Both scheduled runners passed and wrote the same 157 bytes. Four fresh single-file controls used the original binaries, 16-core affinity and 16-server cap in stock, prototype, ported stock and stock order. All six selected cases passed on their first attempt each time. Every LLVM output matched the original scheduled output byte-for-byte. The full-suite verdict difference remains in the comparison. The logs do not identify which process, if any, held the file. [Control results](odd-sized-buffer-control.json) · [Four native run logs, outputs and cleanup records](odd-sized-buffer-control.zip)

At 16 cores in Debug, all three runners reported 247 final failures. The port and stock differed on two individual cases. The port exhausted its deadline on `slang-unit-test-tool/lockFileSync.internal`, which stock passed. Stock reported no reply from its live worker on `tests/neural/mma-tiled-backward-test.slang.3 (cuda)`, which the port passed. Stock and the independent prototype matched on every reported case history. Timing differences involving the port include these differences in work.

The two scheduled implementations issued the same 21,283 native calls in the same order within each case. The prototype received the lock unit’s reply in 0.159 s. The port’s live worker returned no bytes before its 300.117 s request deadline. For the last 274.124 s of that wait it was the only dispatched native request without a terminal event. Across 273.852 s of complete samples in that interval the entire tree consumed 18.25 CPU-seconds, averaging 0.067 cores. The test starts 32 threads contending on a file lock; the captured trace cannot identify a blocked instruction inside the worker. The stock CUDA timeout left an empty output where the successful port case wrote 21 bytes. All three runners retained 142 matching replay recordings. [Request and sampler measurements](debug-16-lock-wait.json) · [Reproduction helper](../../../slang-test-cpp-review/rpc_tail.py)

The matrix comprises 30 local full default-suite invocations. Each of the two build configurations has five matched settings and three runners. Each invocation uses the normal file and unit selections and retries. The only stock arguments for selection and worker allocation are `-use-test-server -server-count N`. The two scheduled implementations use the same frozen default-suite cost history, the same native worker, and their native event ledger. The port runs as `slang-test.exe -test-schedule-history <path>`. The independent prototype uses `slang-test-cpp.exe --cpp-schedule history --cpp-history <path>`. Trace writes are included in both scheduled timings. The stock reference uses its original coordinator and worker with its native console reporting. All three load the same corrected compiler and native unit module within each build configuration.

| Physical cores | Test servers | Workstation allocation |
|---:|---:|---|
| 1 | 1 | 1 performance core |
| 2 | 2 | 2 performance cores |
| 4 | 4 | 4 performance cores |
| 8 | 8 | 8 performance cores |
| 16 | 16 | 8 performance cores and 8 efficiency cores |

The Win32 Job Object constrains the whole process tree. Each arm uses a fresh source fixture and private SDK. Its coordinator affinity and inherited job mask are recorded and checked. The experiment mutex is shared with builds, controls and all other local runner timings. Launch order rotates between conditions. The preselected 8-core group runs first. This matrix uses one invocation per runner and setting. Small timing differences require repeat measurements to establish their direction. A change in the executed cases or their retries can also change runtime.

The independent executable is frozen from the corrected CI prototype trial. The integrated port also contains the stock Debug file-retry threshold correction. The per-case and recording comparisons check the effect of this difference on the workload. Release and Debug use their respective pinned source and module revisions. Hardware T4 and hosted CI runs are outside this local workstation comparison.

[Binary identities, CPU topology, logical processor selections and arm order](plan.json) · [Stock port and patch series](../stock-ports/README.md) · [Independent prototype](../rollout-corrections/README.md)

## Four-core Debug result

Stock finished the full default suite in 3,741.28 s, the independent prototype in 4,149.51 s and the port in 4,175.51 s. Mean core use was 3.69, 3.91 and 3.90 respectively. The prototype matched all 21,895 stock case histories and took 408.23 s longer. Across the tree it used 2,387.84 extra CPU-seconds, of which 1,317.02 accrued in the coordinator. The port used 2,448.88 extra CPU-seconds, including 1,263.38 in its coordinator. The timings are from one run per implementation. [Stock process times](debug-default-4c-4s-stock.zip) · [Prototype process times](debug-default-4c-4s-prototype.zip) · [Port process times](debug-default-4c-4s-scheduled.zip)

All three runs reported 240 final failures. Each reported an unresponsive worker on the same five CUDA neural cases and two worker losses on the same Vulkan case. The port differed on one attempt. Its graphics callback unit reported the same two empty-buffer assertions seen in the four-core Release run, then passed on its second native call. All 142 normalized recordings matched, and the executable audit found no differing programs. The fixture audit records the remaining shader-value and representation differences by path. Both scheduled runners exited with zero descendants at the cleanup grace check. Stock had two descendants at that check, and the harness drained the tree. [Three-way comparison](debug-4c-4s.json) · [Case and fixture differences](debug-4c-4s-comparisons.zip) · [Direct callback control in Release](#release-four-core-callback-control)

A direct follow-up measured coordinator CPU while four external compiler cases ran. Waiting on the child process handle reduced empty-pipe polling from roughly eight million iterations to 1,500 in both repetitions. [Windows external-child wait measurements](../external-process-wait/README.md)

## Reproduction

After building the [stock port and the corrected SDKs](../stock-ports/reproduction.md), run the following from the review checkout. Each suite arm includes the process-tree CPU, peak commit and cleanup measurements. The audit compares first and final signals, all intervening reports, executable products and every native recorder-session member with its multiplicity. It audits the retained files across the staged suite fixture. The three-way utilization charts use the same five-second bins and worker measurements as the original review.

```powershell
$helpers = 'tools/slang-test-cpp-review'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
$corrected = '../output/cpp-runner/rollout-corrections'
$ports = '../output/cpp-runner/stock-ports'
$out = '../output/cpp-runner/stock-ports-default-core-sweep-reproduction'
python -B "$helpers/stock_port_core_sweep.py" $out $ports $corrected $harness
if ($LASTEXITCODE) { throw 'Matrix arm failed to complete' }
python -B "$helpers/stock_port_core_review.py" $out $ports $corrected "$out/review" $harness
if ($LASTEXITCODE) { throw 'Outcome audit failed' }
python -B "$helpers/stock_port_core_plot.py" $out $ports $corrected "$out/review"
if ($LASTEXITCODE) { throw 'Core plot failed' }
python -B "$helpers/stock_port_scaling.py" $out "$out/review" $harness
```

## Release four-core callback control

The direct-worker control sent 128 framed invocations of the callback unit test per condition. In the four-worker condition four separate workers issued one invocation each per wave on the four original physical cores. The one-worker condition issued all calls in sequence. Both binaries loaded the same graphics-unit test module. The recorded full-suite failure and its successful retry remain in the workload comparison.

| Native worker build | Concurrent workers | Calls | Passed | Both original empty-buffer assertions | Other failures |
|---|---:|---:|---:|---:|---:|
| stock | 1 | 128 | 128 | 0 | 0 |
| scheduled | 4 | 128 | 128 | 0 | 0 |
| stock | 4 | 128 | 126 | 2 | 0 |
| scheduled | 1 | 128 | 128 | 0 | 0 |

The repeated calls measure this isolated workload. The four-worker condition intentionally places four copies of the same unit on the machine together. [Binary identities and outcomes](debug-callback-control.json) · [Native replies, stderr and Job cleanup](debug-callback-control.zip)
