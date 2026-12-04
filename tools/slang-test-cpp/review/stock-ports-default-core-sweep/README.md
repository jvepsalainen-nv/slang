# Default-suite comparison of stock, the independent prototype and the port

![Release and Debug full default-suite runtimes by physical core count](full-suite-runtime.png)

The chart compares the original stock coordinator with the independent native coordinator, one test server per physical core. Within each build they use the same corrected compiler and unit-test DLLs. The Release and Debug fixture revisions shown in the chart both predate upstream PR #14847. [Measured runtimes, CPU use, peak memory and native workload comparisons](measurements.md) · [Runtime chart generator](../../../slang-test-cpp-review/core_runtime_chart.py)

In Debug, the prototype took longer at two and four cores and finished sooner at eight and sixteen. The table shows prototype minus stock within each pair. A positive CPU value means more processor time was consumed. Each pair matched on all 21,895 case histories and 142 normalized recordings. There were 240 final failures per runner at two, four and eight cores, and 247 at sixteen.

| Debug cores / servers | Elapsed change (s) | Coordinator CPU change (s) | Descendant CPU change (s) | Mean cores used, stock → prototype |
|---|---:|---:|---:|---:|
| [2 / 2](debug-2c-2s.json) | +68.13 | +721.34 | −24.77 | 1.87 → 1.95 |
| [4 / 4](debug-4c-4s.json) | +408.23 | +1,317.02 | +1,070.83 | 3.69 → 3.91 |
| [8 / 8](debug-8c-8s.json) | −171.89 | −71.23 | −49.81 | 6.98 → 7.58 |
| [16 / 16](debug-16c-16s.json) | −554.05 | −70.48 | −507.59 | 9.67 → 13.75 |

At sixteen cores, the prototype consumed 3.5% fewer CPU-seconds across the tree while finishing 32.1% sooner. Its average utilization rose from 60.4% to 85.9% of the sixteen-core allocation. The separation was visible early. Across complete sample intervals in the first 300 s, stock averaged 10.17 cores and the prototype 15.51. At 900–1,150 s the two averaged 8.96 and 8.86. Stock was still running at 1,200–1,500 s, averaging 4.00 cores. The suite visits files in a different order in the two runs. To reproduce the window means, divide the change in `tree_cpu_s` by the change in `t_s` between the first and last `run.workers.json` samples inside each window. These totals count time on performance and efficiency cores equally and include event recording. [Sixteen-core stock](debug-default-16c-16s-stock.zip) · [Sixteen-core prototype](debug-default-16c-16s-prototype.zip)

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

## Repeatability at eight cores

The Release patch comparison repeated the eight-core stock default suite with the same runner, worker, compiler, test modules, environment, CPU mask and eight-server limit. The earlier stock run took 430.65 s and the repeat took 445.53 s, a difference of 14.88 s (3.5%). Both runs produced identical first, retry and final reports for 21,892 cases. All audited executables and 142 normalized recordings matched. Neither run logged an RPC fault. Peak process-tree commit was 42.02 and 42.06 GiB. This gives a second observation of stock runtime for the eight-core Release configuration. [Sweep reference](release-8c-8s.json) · [Stock patch-comparison protocol](../stock-ports/reproduction.md)

The full port also repeated the eight-core Release default suite using the same ported executable, native worker and history file. The stock and port elapsed times were **430.65 → 352.88 s** in the sweep and **445.53 → 365.48 s** in the patch comparison, savings of **18.1% and 18.0%**. Peak tree commit fell from 42.02 to 34.63 GiB and from 42.06 to 35.67 GiB. In the second comparison, buffered pipes and blocking input with stock scheduling took 432.73 s. Enabling the supervised scheduler and its history reduced that by another 67.26 s. The two full-port runs matched on all 21,892 case histories, 21,278 per-case native requests, the audited executables and 142 normalized recordings. All process trees were empty after cleanup. [First eight-core comparison](release-8c-8s.json) · [Stock patch measurements](../stock-ports/README.md)

## Release scaling for the four-patch port

With one physical performance core and one test server, stock took 2,748.39 s and the four-patch port took 2,288.92 s, a saving of 459.47 s (16.7%). The port used 101.27 fewer CPU-seconds across the process tree, while mean core use rose from 0.785 to 0.898. Peak tree commit was 12.52 GiB for stock and 12.12 GiB for the port. Both exited 1, matched all 21,892 case histories, all 13 audited executables and all 142 normalized recording sessions. Neither logged a worker transport fault. Stock still had two build helpers (`mspdbsrv.exe` and `vctip.exe`) at the 15-second cleanup check. The port had zero at that check, and both trees were empty after cleanup. The measurements cover one full invocation of each runner. The three-runner comparison also checks retained fixture outputs.

With the tree pinned to one logical CPU, wall seconds minus charged tree CPU-seconds measures time the allocation spent outside that process tree. Between the first and last samples while each coordinator was alive, this time fell from 591.93 s to 233.62 s. Of the 459.48 s saved in those windows, 358.31 s (78%) came from using more of the allocation and 101.17 s from consuming less CPU time. The native worker group was running on a CPU at 74.1% of stock scheduler snapshots and 84.5% of port snapshots, weighting each snapshot by its preceding interval. Each window excluded less than 0.45 s of startup and shutdown. To reproduce the split, subtract the first from the last `t_s` and `tree_cpu_s` in each `run.activity.json`. This calculation includes time available to other processes and time when the CPU was idle. It does not identify a particular native wait.

One run at each allocation used one test server per physical core. The first eight cores were performance cores. The sixteen-core allocation added eight efficiency cores.

| Cores and servers | Elapsed s | One-core elapsed / run elapsed | Mean cores used | Tree CPU-s | Peak tree GiB |
|---:|---:|---:|---:|---:|---:|
| 1 | 2,288.92 | 1.00× | 0.90 | 2,055.09 | 12.12 |
| 2 | 1,260.17 | 1.82× | 1.79 | 2,260.38 | 15.10 |
| 4 | 739.70 | 3.09× | 3.53 | 2,611.41 | 21.46 |
| 8 | 352.88 | 6.49× | 6.32 | 2,228.81 | 34.63 |
| 16 | 337.10 | 6.79× | 10.37 | 3,496.92 | 52.19 |

The one-core run used the same ported executable and worker. It accounted for 21,892 cases (20,647 passed, 1,012 ignored and 233 failed), issued 21,278 native requests and recorded zero worker faults. At 2, 8 and 16 cores, all case histories and per-case native sequences matched the one-core run. The four-core run retried the graphics callback unit. All five runs agreed on the audited executables and all 142 normalized recordings, exited 1, and had zero descendants at the cleanup grace check. The four-core elapsed ratio includes the extra attempt. [Callback reproduction](#release-four-core-callback-control)

Going from 8 to 16 cores and servers saved a further 15.78 s in this pair. It consumed an additional 1,268.11 process-tree CPU-seconds and 17.56 GiB of peak committed memory. This gives a concrete local tradeoff for CI machines with a similar mix of cores and memory. [Eight-core records](release-8c-8s.json) · [Sixteen-core records](release-16c-16s.json)

## Two-core Debug result

| Debug default, two cores and two servers | Elapsed s | Mean cores | Coordinator CPU-s | Process-tree CPU-s | Peak tree GiB |
|---|---:|---:|---:|---:|---:|
| Stock | 6,995.93 | 1.869 | 168.62 | 13,077.48 | 15.47 |
| Independent prototype | 7,064.06 | 1.950 | 889.97 | 13,774.06 | 15.98 |
| Four patches on stock | 7,272.71 | 1.949 | 1,106.97 | 14,174.31 | 15.25 |

Stock finished first in this single comparison. The prototype took 68.13 s (1.0%) longer and the port took 276.78 s (4.0%) longer. The port consumed 1,096.83 more tree CPU-seconds than stock. Of those, 938.34 were in the coordinator and 158.48 in its descendants. The measurements attribute CPU consumption to processes. They leave the individual functions responsible open.

All three runs matched on 21,895 case histories, the audited executables and all 142 normalized recordings. All reported 240 final failures, including the same five CUDA request timeouts and the same Vulkan case that lost its worker twice. The two scheduled runners matched on every per-case native method, attempt and transport replay. Both recorded the original and replacement Vulkan workers exiting with `0xC0000005`. Stock had three descendants at the grace check, and both scheduled runners had zero. Final Job cleanup left all three trees empty. [Vulkan case and driver diagnostics](../stock-ports/gpu-device-cache.md) · [Three-way timing, fault and fixture counts](debug-2c-2s.json) · [Retained fixture comparisons by path](debug-2c-2s-comparisons.zip)

The retained fixture audit also found numerical differences despite those identical verdicts. For `warped-sampling-1d.slang`, two shader float values differed from stock on two backends with the prototype and on three backends with the port. Both comparisons differed from stock in unchecked array elements of `legalize-defuse-no-zero-init.slang`. The archive identifies each affected path and classifies the remaining compiler representation differences. [Per-path fixture audit](debug-2c-2s-comparisons.zip)

The history-scheduled independent prototype dispatched two CUDA cases 4.41 s after launch. They were variant 8 of `mma-tiled-layout-test-multi-warps.slang` and `mma-tiled-layout-test-single-warp.slang`. By 4.88 s the coordinator had another 64 file groups queued. Both worker slots stayed occupied by the initial requests until the 300 s native request deadline. Both worker faults were recorded at 304.5 s, and the next two requests started at 304.6 s. The two-core stock run also reported a timeout on each of these cases.

Across the 140 complete sample intervals inside seconds 10–300, the process tree averaged **1.994 of two cores** and **1.992 native workers running on a CPU** over 288.53 s. All 140 RTX 4090 utilization samples read 0%. During this window both cores were busy on requests that ultimately timed out. The adapter samples cannot resolve GPU activity between samples or identify which native function consumed CPU. To reproduce the CPU mean, divide the change in `tree_cpu_s` by elapsed seconds between the boundary samples in `run.workers.json`. The two `dispatch` and `worker_fault` pairs in `events.jsonl` identify the requests. [Sampler and worker measurements](../../../slang-test-cpp-review/trial_sampler.py)

The port dispatched the same two CUDA cases and filled its 64-group queue by 2.58 s. Both requests reached the 300-second deadline. In the corresponding 141 complete sample intervals, the tree averaged 1.993 cores over 289.10 s. All 141 GPU readings were 0%. Both scheduled implementations therefore kept almost two cores occupied in this window while making no progress through the waiting groups.

## Reproduction

The one-core stock command keeps `-use-test-server` and sets `-server-count 1`. At that count stock dispatches files and units from serial loops in the coordinator. With two or more servers it dispatches them through its parallel loop. Native requests that select the test-server still cross the process boundary at one server. Thus stock’s one-to-two-core comparison changes both the hardware allocation and the coordinator dispatch path. Both pinned builds use this rule. [Release file dispatch](https://github.com/jvepsalainen-nv/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-test/slang-test-main.cpp#L7742) · [Debug unit dispatch](https://github.com/jvepsalainen-nv/slang/blob/d1e043f56df51cbc5b8d574eaf590c74e8326f26/tools/slang-test/slang-test-main.cpp#L8004)

After building the [stock port and the corrected SDKs](../stock-ports/reproduction.md), run the following from the review checkout. Each suite arm includes the process-tree CPU, peak commit and cleanup measurements. The audit compares first and final signals, all intervening reports, executable products and every native recorder-session member with its multiplicity. It audits the retained files across the staged suite fixture. The three-way utilization charts use the same five-second bins and worker measurements as the original review. Within each core-count column all three traces share the same absolute-seconds axis. Each column spans its own longest run, and the elapsed labels give the cross-core comparison.

The plotting commands below require ReportLab, Pillow and pypdfium2. The review scripts import successfully with Python 3.12.14, ReportLab 4.4.9, Pillow 13.0.0 and pypdfium2 5.13.0. Use that environment for the chart command if the trial harness uses a different interpreter.

To regenerate the elapsed-time chart from the per-configuration JSON files and archived runs in the review branch, run this from the checkout root. The command writes the PNG to the current directory and requires no compiler or benchmark run.

```powershell
python -B tools/slang-test-cpp-review/core_runtime_chart.py tools/slang-test-cpp/review/stock-ports-default-core-sweep full-suite-runtime.png
```

To collect fresh suite measurements on the trial workstation, use the commands below.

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
