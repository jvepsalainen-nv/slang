# Default-suite comparison of stock, the independent prototype and the port

![Release and Debug full default-suite runtimes by physical core count](full-suite-runtime.png)

The chart compares the original stock coordinator with the independent native coordinator, one test server per physical core. Within each build they use the same corrected compiler and unit-test DLLs. The Release and Debug fixture revisions shown in the chart both predate upstream PR #14847. [Measured runtimes, CPU use, peak memory and native workload comparisons](measurements.md) · [Runtime chart generator](../../../slang-test-cpp-review/core_runtime_chart.py)

There is also an eight-core Release measurement from the December 3 upstream checkout, `f09b2bbfe`. Pristine upstream took 452.30 s. The independent coordinator took 374.97 s and 380.49 s in the two runs bracketing the device-order experiment on the same fixture revision. All three used eight servers and identical CPU affinity and reported the same 21,887 case histories. The compiler, worker and unit-module binaries differed between pristine upstream and the prototype. Of 126 stock and 142 prototype replay sessions, 123 matched. These are absolute timings from separate trials. The 1/2/4/8/16-core curves above use the matched compiler and unit DLLs of their own sweep. [Pristine upstream protocol and run](../tot-device-order/pristine.zip) · [Prototype protocols and comparison results](../prototype-device-order/README.md)

In Debug, the prototype took longer at two and four cores and finished sooner at eight and sixteen. The table shows prototype minus stock within each pair. A positive CPU value means more processor time was consumed. Each pair matched on all 21,895 case histories and 142 normalized recordings. There were 240 final failures per runner at two, four and eight cores, and 247 at sixteen.

| Debug cores / servers | Elapsed change (s) | Coordinator CPU change (s) | Descendant CPU change (s) | Mean cores used, stock → prototype |
|---|---:|---:|---:|---:|
| [2 / 2](debug-2c-2s.json) | +68.13 | +721.34 | −24.77 | 1.87 → 1.95 |
| [4 / 4](debug-4c-4s.json) | +408.23 | +1,317.02 | +1,070.83 | 3.69 → 3.91 |
| [8 / 8](debug-8c-8s.json) | −171.89 | −71.23 | −49.81 | 6.98 → 7.58 |
| [16 / 16](debug-16c-16s.json) | −554.05 | −70.48 | −507.59 | 9.67 → 13.75 |

Moving from eight to sixteen cores changed the work completed in Debug. Stock and the independent prototype both passed seven CUDA neural cases at eight cores and timed out on those same seven at sixteen. All other case histories were identical across these two widths for each runner. The prototype's seven successful requests took 261.49–284.10 s each at eight cores. At sixteen cores each waited 300.08–300.13 s and received zero reply bytes. Together they consumed 1,915.20 worker-seconds at eight cores and 2,100.70 at sixteen, even as the full suite finished sooner. These durations overlap across workers. At each width the two runners match on all case histories. The slope between widths includes the change in outcomes. The traces establish the deadlines and leave their native cause open. [Eight-core results](debug-8c-8s.json) · [Sixteen-core results](debug-16c-16s.json) · [Eight-core prototype trace](debug-default-8c-8s-prototype.zip) · [Sixteen-core prototype trace](debug-default-16c-16s-prototype.zip)

Both scheduled Debug runners passed `tests/neural/mma-tiled-layout-test-single-warp-arbitrary-size.slang.8 (cuda)` at 1, 2, 4 and 8 cores. At 16 cores, both reached the 300-second read deadline with zero reply bytes. The table measures the first native request for that case, from dispatch to reply or fault, with one server per physical core.

| Debug runner | 1 core | 2 cores | 4 cores | 8 cores | 16 cores |
|---|---:|---:|---:|---:|---:|
| Four-patch port | 255.61 s | 263.89 s | 269.64 s | 278.27 s | 300.09 s, timeout |
| Independent prototype | 252.94 s | 272.21 s | 269.58 s | 277.89 s | 300.08 s, timeout |

The CPU and GPU samples also cover the intervals when at least one of those seven requests was outstanding. In the prototype's eight-core run the tree averaged 7.78 cores across 824.77 sampled seconds, and the RTX 4090 averaged 1.05% busy. At sixteen cores the tree averaged 15.54 cores across 764.60 sampled seconds and the adapter averaged 6.12% busy. GPU activity peaked at 37% and 67%, respectively. This places the timeouts in a CPU-busy part of the suite with intermittent GPU work. The GPU readings cover the whole adapter, and the CPU totals include concurrent tests. To reproduce, align dispatch and reply timestamps to process launch using the run epoch, merge the overlapping intervals for the seven cases, and use only consecutive samples wholly inside each merged interval. Weight GPU readings by sample duration. [Eight-core trace and adapter samples](debug-default-8c-8s-prototype.zip) · [Sixteen-core trace and adapter samples](debug-default-16c-16s-prototype.zip)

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

## Rollout decision after the matched-core sweep

**Retain stock as the production gate and keep the ported scheduler opt-in.** All 30 local full default-suite invocations completed, accounted for every selected case and had zero processes left after cleanup. The planned runs were exclusive. Each configuration has one timed run per implementation. The results describe this workstation.

| Implementation | Lower wall time than stock | Matched stock on case histories, exit, audited executables and normalized recordings |
|---|---:|---:|
| Independent prototype | 7 / 10 | 9 / 10 |
| Four-patch port | 8 / 10 | 6 / 10 |

The first count includes runs with workload differences. The second covers the listed checks. The per-row fixture audits also identify differences in retained files. The frozen prototype skipped the 17 deferred file retries that stock performed in the dedicated Debug control. The port reproduced those retries. In the 16-core Debug full suite the port and stock still differed on the lock unit and a CUDA case. [Per-row comparisons and retained files](measurements.md) · [Changes in workload across widths](scaling-workload.md) · [Verified timing intervals](exclusive-intervals.json) · [Retry control](../stock-ports/file-retry-boundary.json) · [Patch-by-patch decision](../stock-ports/README.md)

## Four-core Debug result

Stock finished the full default suite in 3,741.28 s, the independent prototype in 4,149.51 s and the port in 4,175.51 s. Mean core use was 3.69, 3.91 and 3.90 respectively. The prototype matched all 21,895 stock case histories and took 408.23 s longer. Across the tree it used 2,387.84 extra CPU-seconds, of which 1,317.02 accrued in the coordinator. The port used 2,448.88 extra CPU-seconds, including 1,263.38 in its coordinator. The timings are from one run per implementation. [Stock process times](debug-default-4c-4s-stock.zip) · [Prototype process times](debug-default-4c-4s-prototype.zip) · [Port process times](debug-default-4c-4s-scheduled.zip)

All three runs reported 240 final failures. Each reported an unresponsive worker on the same five CUDA neural cases and two worker losses on the same Vulkan case. The port differed on one attempt. Its graphics callback unit reported the same two empty-buffer assertions seen in the four-core Release run, then passed on its second native call. All 142 normalized recordings matched, and the executable audit found no differing programs. The fixture audit records the remaining shader-value and representation differences by path. Both scheduled runners exited with zero descendants at the cleanup grace check. Stock had two descendants at that check, and the harness drained the tree. [Three-way comparison](debug-4c-4s.json) · [Case and fixture differences](debug-4c-4s-comparisons.zip) · [Direct callback control in Release](#release-four-core-callback-control)

A direct follow-up measured coordinator CPU while four external compiler cases ran. Waiting on the child process handle reduced empty-pipe polling from roughly eight million iterations to 1,500 in both repetitions. [Windows external-child wait measurements](../external-process-wait/README.md)

## Repeatability at eight cores

The earlier blocking-input trial repeated each full suite five times per runner at eight physical cores and eight servers. Median default-suite runtime was 430.59 s for stock and 347.35 s for that prototype. Median generated-suite runtime was 77.63 s and 54.37 s, respectively. The largest paired prototype-to-stock peak commit ratio was 0.955 on default and 1.024 on generated. Those measurements apply to the earlier executable. Each point in the matched-core chart uses one run. [Five-pair measurements and per-run ratios](../blocking-default/rollout.json) · [Executable history and correctness differences](../blocking-default/README.md)

The Release patch comparison repeated the eight-core stock default suite with the same runner, worker, compiler, test modules, environment, CPU mask and eight-server limit. The earlier stock run took 430.65 s and the repeat took 445.53 s, a difference of 14.88 s (3.5%). Both runs produced identical first, retry and final reports for 21,892 cases. All audited executables and 142 normalized recordings matched. Neither run logged an RPC fault. Peak process-tree commit was 42.02 and 42.06 GiB. This gives a second observation of stock runtime for the eight-core Release configuration. [Sweep reference](release-8c-8s.json) · [Stock patch-comparison protocol](../stock-ports/reproduction.md)

The full port also repeated the eight-core Release default suite using the same ported executable, native worker and history file. The stock and port elapsed times were **430.65 → 352.88 s** in the sweep and **445.53 → 365.48 s** in the patch comparison, savings of **18.1% and 18.0%**. Peak tree commit fell from 42.02 to 34.63 GiB and from 42.06 to 35.67 GiB. In the second comparison, buffered pipes and blocking input with stock scheduling took 432.73 s. Enabling the supervised scheduler and its history reduced that by another 67.26 s. The two full-port runs matched on all 21,892 case histories, 21,278 per-case native requests, the audited executables and 142 normalized recordings. All process trees were empty after cleanup. [First eight-core comparison](release-8c-8s.json) · [Stock patch measurements](../stock-ports/README.md)

## Release scaling for the four-patch port

With one physical performance core and one test server, stock took 2,748.39 s and the four-patch port took 2,288.92 s, a saving of 459.47 s (16.7%). The port used 101.27 fewer CPU-seconds across the process tree, while mean core use rose from 0.785 to 0.898. Peak tree commit was 12.52 GiB for stock and 12.12 GiB for the port. Both exited 1, matched all 21,892 case histories, all 13 audited executables and all 142 normalized recording sessions. Neither logged a worker transport fault. Stock still had two build helpers (`mspdbsrv.exe` and `vctip.exe`) at the 15-second cleanup check. The port had zero at that check, and both trees were empty after cleanup. The measurements cover one full invocation of each runner. The independent prototype finished in 2,179.72 s, 568.68 s (20.7%) sooner than stock in this pair. It consumed 1,974.39 tree CPU-seconds and peaked at 12.05 GiB. It matched stock and the port on all case histories, executables and recordings, exited 1 and had no worker faults or descendants at the grace check. The prototype and port also issued the same 21,278 native requests in the same order within each case. The three-runner comparison separately checks retained fixture outputs.

On one logical CPU, wall seconds minus charged tree CPU-seconds measures time the allocation spent outside the test process tree. This accounts for 386.82 s (68%) of the independent prototype’s time saving and 358.31 s (78%) of the port’s saving over stock during the sampled windows.

| One-core Release runner | Sampled wall s | Tree CPU-s | Seconds outside the test tree | Native worker group running at a snapshot |
|---|---:|---:|---:|---:|
| Stock | 2,747.96 | 2,156.03 | 591.93 | 74.1% |
| Independent prototype | 2,179.26 | 1,974.16 | 205.11 | 84.7% |
| Four-patch port | 2,288.48 | 2,054.86 | 233.62 | 84.5% |

Each window spans the first through last process-tree sample during coordinator execution, omitting less than 0.46 s per run. Subtract the first from the last `t_s` and `tree_cpu_s` in each `run.activity.json` to reproduce the times. The worker percentage weights each `worker_running` snapshot by its preceding interval. Seconds outside the test tree can include CPU idle time and time used by other processes.

The one-core dispatch traces separate a free server from a server holding a file or unit group. Each row covers the same 21,892-case Release selection. An eligible group has satisfied its recorded output reservations and device permit.

| One-core runner | Worker assigned (% of wall) | Native request in flight (% of wall) | Free server with eligible work (s) | Unused core-seconds while assigned |
|---|---:|---:|---:|---:|
| Independent prototype | 99.2 | 91.5 | 0.08 | 194.24 |
| Four-patch port | 99.1 | 90.5 | 0.08 | 222.09 |

The unused-core estimate divides each sampled CPU increment proportionally across the admission states in that sample interval. The native request interval spans dispatch through reply or fault. To reproduce these metrics, run the scheduling analysis on the two one-core Release arm directories. [Measured states, phase bounds and event hashes](release-1c-scheduling.json) · [Scheduling analysis](../../../slang-test-cpp-review/schedule_headroom.py)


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

## One-core Debug result

Stock took 14,104.91 s. The independent coordinator took 13,034.13 s (7.6% lower), and the four-patch port took 13,128.04 s (6.9% lower). Average use of the assigned core rose from 93.6% to 98.1% and 98.0%, respectively. Of the prototype’s 1,070.78 s saving, 419.63 s came from lower charged process-tree CPU time. The remaining 651.15 s came from reducing time when the core was outside the measured tree. Both scheduled runners had empty process trees at the grace check. Stock retained one MSVC telemetry helper, `vctip.exe`, which Job cleanup removed. [Timing, CPU, peak committed memory and cleanup](debug-1c-1s.json)

All three runners matched on every report for 21,895 cases, all 13 normalized executables and all 142 normalized recordings. Five CUDA requests reached their deadlines in every run. On one of these, `mma-tiled-layout-test-single-warp.slang.8 (cuda)`, stock retained a 25-byte output containing `type: uint32_t` followed by five lines containing `1`. Both scheduled runners retained an empty file. The captures establish a difference in the on-disk result of a timed-out case. They do not determine when the worker finished writing relative to the deadline. The audit also records two shader outputs with differing float values and one with differing unchecked array elements in each comparison against stock. [Per-path fixture comparisons](debug-1c-1s-comparisons.zip) · [Stock and scheduled Vulkan crash evidence](../stock-ports/gpu-device-cache.md)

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

At one core and one server, the four-patch Debug port began with the same CUDA case, `mma-tiled-layout-test-multi-warps.slang.8`. The queue reached 64 groups by 4.754 s on the coordinator event clock. Request 1 exhausted its 300.105 s deadline with its worker still running and zero reply bytes. Request 2 went to a fresh worker generation. It passed `.9 (cuda)` after 160.416 s. The request write took 6 µs, the first reply byte arrived 160.416 s after the write, and the remaining read and decode took 60 µs and 113 µs respectively. Across the 137 complete sampler intervals inside parent seconds 10–300, the tree averaged 0.994 of its one core over 287.69 s. The RTX 4090 reported 0% busy in 102 samples and 1–11% in the other 35. The same case reached a reply deadline on all twelve completed Debug runs at 2, 4, 8 and 16 cores, including the four stock references. A full core and a full queue in this one-core run therefore coexisted with a five-minute wait for the first result. The device-wide samples do not identify which workload used the GPU.

The history scheduler starts expensive groups early. The first 26 completed native requests in the one-core Debug port covered four neural test files and occupied its worker for 3,129.28 s. The same 26 calls in the two-core port had the same reply or fault outcomes and consumed 3,145.82 worker-seconds. They accounted for 23.8% of its total native request time despite representing only 26 of 21,283 calls. Counting completed requests alone understates early progress in this run. The two-core total sums overlapping worker intervals. [Two-core event trace](debug-default-2c-2s-scheduled.zip)

## Reproduction

The one-core stock command keeps `-use-test-server` and sets `-server-count 1`. At that count stock dispatches files and units from serial loops in the coordinator. With two or more servers it dispatches them through its parallel loop. Native requests that select the test-server still cross the process boundary at one server. Thus stock’s one-to-two-core comparison changes both the hardware allocation and the coordinator dispatch path. Both pinned builds use this rule. [Release file dispatch](https://github.com/jvepsalainen-nv/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-test/slang-test-main.cpp#L7742) · [Debug unit dispatch](https://github.com/jvepsalainen-nv/slang/blob/d1e043f56df51cbc5b8d574eaf590c74e8326f26/tools/slang-test/slang-test-main.cpp#L8004)

After building the [stock port and the corrected SDKs](../stock-ports/reproduction.md), run the following from the review checkout. Each suite arm includes the process-tree CPU, peak commit and cleanup measurements. The audit compares first and final signals, all intervening reports, executable products and every native recorder-session member with its multiplicity. It audits the retained files across the staged suite fixture. The three-way utilization charts use the same five-second bins and worker measurements as the original review. Within each core-count column all three traces share the same absolute-seconds axis. Each column spans its own longest run, and the elapsed labels give the cross-core comparison.

The plotting commands below require ReportLab, Pillow and pypdfium2. The review scripts import successfully with Python 3.12.14, ReportLab 4.4.9, Pillow 13.0.0 and pypdfium2 5.13.0. Use that environment for the chart command if the trial harness uses a different interpreter.

To regenerate the elapsed-time chart from the per-configuration JSON files and archived runs in the review branch, run this from the checkout root. The command writes the PNG to the current directory and requires no compiler or benchmark run.

```powershell
python -B tools/slang-test-cpp-review/core_runtime_chart.py tools/slang-test-cpp/review/stock-ports-default-core-sweep full-suite-runtime.png
```

When an ongoing local sweep has completed both timed runs at a given width and its fixture comparison is still pending, append `--local-runs PATH_TO_SWEEP/arms` to the chart command. It compares case histories, executables and recording inventories from the completed runs, checks the timing and allocation against their raw records, and labels the pending fixture audit on the figure.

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

[Direct comparison of each runner’s one-core workload with its 2/4/8/16-core runs](scaling-workload.md)
