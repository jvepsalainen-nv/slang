# Independent C++ Slang test coordinator trial

Stock `slang-test` remains the production gate. The independent coordinator runs both complete suites through the original Release compiler, native test servers, unit registries, FileCheck and render tools. Its Windows executable for the final comparison has SHA-256 `322c49ec59c51c55bb04c36df63ff9aef40e4578a929ea972d64591bf0c5dec9`. All five primary pairs are complete for each suite. Median wall time fell 15.1% on default and 11.7% on generated. [Executables](executables/README.md) · [Local reproduction](../README.md) · [Trial plan](../PLAN.md)

## What stock establishes

The initial stock baseline selected 21,892 IDs in the default suite and 6,880 in the generated suite. It reported one final verdict per ID. The default had 233 failures. The generated suite had 192 failures and 67 expected failures. Both processes exited 1. Parity therefore requires reproducing the selected cases, first attempts, retries and final failure signal. A lower failure count on its own cannot establish an improvement. [Case ledgers, time series and commands](baseline/README.md)

Every primary run uses eight physical performance cores on the same Windows workstation. Four, eight and sixteen server slots test the effect of worker concurrency at fixed CPU capacity. Separate one-core and sixteen-core observations change both the hardware allocation and the worker cap. The sixteen-core allocation includes eight efficiency cores. Windows Job Object peak commit measures the maximum committed memory across the process tree. [Stock topology and affinity](baseline/default/protocol.json) · [Early scaling controls](shutdown-stress/README.md)

An independent pass over all 20 primary case ledgers compared each run with the pre-tuning stock inventory. Every default run contained precisely the same 21,892 IDs and every generated run the same 6,880. Comparing the complete sequences of console reports within each pair found three default case differences across five pairs and one generated case difference. One of those four differences changed a final verdict. [Default per-pair checks](arms/default-five-pairs.json) · [Generated per-pair checks](arms/generated-five-pairs.json)

## Five default-suite pairs on eight physical cores

Median elapsed time fell from **423.94 to 359.84 seconds** (15.1%). The median paired time ratio was 0.853, with individual ratios from 0.846 to 0.868. The largest prototype-to-stock peak memory ratio was 0.901. All five pairs met the default timing and memory targets individually. [Timings, peak commit, case-ledger hashes and discrepancies](arms/default-five-pairs.json)

| Pair | Stock s | Prototype s | Stock peak GiB | Prototype peak GiB | Case outcomes | Time at ≥7.6 cores, stock / prototype |
|---:|---:|---:|---:|---:|---|---|
| 1 | 424.40 | 359.07 | 42.09 | 36.17 | Stock retried the debug-info unit. All finals matched. | 70 s (16.5%) / 65 s (18.1%) |
| 2 | 423.94 | 358.68 | 42.26 | 35.81 | Every reported attempt matched. | 80 s (18.9%) / 75 s (20.9%) |
| 3 | 424.44 | 368.21 | 42.73 | 38.18 | Stock failed the LLVM output write. One final differed. | 65 s (15.3%) / 70 s (19.0%) |
| 4 | 420.11 | 360.38 | 41.70 | 37.57 | Every reported attempt matched. | 70 s (16.7%) / 70 s (19.4%) |
| 5 | 421.89 | 359.84 | 41.90 | 34.00 | Prototype retried the file-lock unit. All finals matched. | 80 s (19.0%) / 75 s (20.8%) |

The percentages use parent wall time and time-weighted CPU measurements in five-second bins. The prototype met the 7.6-core threshold for 18.1–20.9% of each default run. All ten processes exited 1 for suite failures and all ten trees were empty after cleanup. The fifth prototype run's extra attempt followed a native `lockCounter == 0` assertion. [File-lock test](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-unit-test/unit-test-lock-file.cpp#L13-L139) · [Denied-write evidence for pair three](outputs/denied-write/README.md)

## Five generated-suite pairs on eight physical cores

Median elapsed time fell from **79.33 to 70.01 seconds** (11.7%). The slowest prototype run still finished before the fastest stock run. The largest paired peak memory increase was 6.4%, within the 10% ceiling. All 6,880 final verdicts matched in every pair. In the first pair the prototype retried `lockFileSync` and passed. The other four pairs had identical first and final verdicts. [Per-pair resource measurements, outcomes and discrepancies](arms/generated-five-pairs.json)

| Pair | Stock s | Prototype s | Stock peak GiB | Prototype peak GiB | Time at ≥7.6 cores, stock / prototype |
|---:|---:|---:|---:|---:|---|
| 1 | 78.92 | 72.95 | 13.67 | 13.59 | 0 s (0.0%) / 0 s (0.0%) |
| 2 | 79.73 | 67.59 | 13.45 | 12.55 | 0 s (0.0%) / 0 s (0.0%) |
| 3 | 79.02 | 70.01 | 13.42 | 13.00 | 0 s (0.0%) / 5 s (7.1%) |
| 4 | 79.33 | 67.79 | 13.57 | 13.05 | 0 s (0.0%) / 0 s (0.0%) |
| 5 | 79.75 | 72.64 | 12.65 | 13.46 | 0 s (0.0%) / 0 s (0.0%) |

The prototype reached 7.6 cores for one five-second interval in pair three. No other generated prototype run and no generated stock run reached that threshold with eight workers. All ten trees were empty after cleanup.

## First primary pair on eight cores with eight servers

| Suite | Runner | Parent seconds | Mean cores | Seconds ≥7.6 cores | Peak tree commit |
|---|---|---:|---:|---:|---:|
| Default | Stock | 424.40 | 5.22 | 70 | 42.09 GiB |
| Default | Prototype | 359.07 | 6.09 | 65 | 36.17 GiB |
| Generated | Stock | 78.92 | 4.55 | 0 | 13.67 GiB |
| Generated | Prototype | 72.95 | 4.55 | 0 | 13.59 GiB |

On default, the prototype finished 65.33 seconds sooner and used 5.92 GiB less peak commit. Its 65 seconds at or above 7.6 cores accounted for 18.1% of its wall time. Stock reached the same threshold for 70 seconds, or 16.5% of its longer run. On generated, the prototype finished 5.97 seconds sooner with essentially the same mean CPU use. These are the preselected first repetitions. The performance gates use five paired repetitions. [Default stock](arms/default-8-r1-stock.zip) · [Default prototype](arms/default-8-r1-prototype.zip) · [Generated stock](arms/generated-8-r1-stock.zip) · [Generated prototype](arms/generated-8-r1-prototype.zip)

Every selected ID received one matching final verdict. On default, stock failed `SlangcSeparateDebugInfoOutput` on its first attempt and passed on retry. Its diagnostic points to the whole-program compile with an explicit stdout path. On generated, the prototype retried `lockFileSync` after the native `lockCounter == 0` assertion. Both stock runs still had one descendant after the supervisor's grace period. Both prototype trees were empty at that point. All four trees were verified empty after cleanup.

The `lockFileSync` diagnostic also reported a failed blocking lock and unlock. The native unit creates a lock file named for its process ID and starts 32 threads against that file. A thread increments the counter even when its lock call fails. The counter alone therefore cannot show that another test acquired the lock. The test log did not record the underlying Windows error code. [Lock test and assertions](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-unit-test/unit-test-lock-file.cpp#L13-L139)

## Saved Rust executable on the default suite

On the same eight performance cores with eight worker slots, stock took 424.40 seconds, the C++ prototype took 359.07 seconds and the saved Rust executable took 358.31 seconds. The C++ times are the preselected first pair. The two C++ runners produced 21,892 final verdicts. Rust produced 21,844, including 144 reported implementation gaps. It omitted 73 IDs present in stock, reported 25 additional IDs and differed on 151 final verdicts among shared IDs. The 0.76-second difference between the two prototypes includes those workload and outcome differences. It cannot establish a relative efficiency advantage. [Stock versus Rust case reconciliation](rust/default-stock-parity.json) · [First C++ pair](#first-primary-pair-on-eight-cores-with-eight-servers)

## Worker count on eight physical cores

In the second default-suite pair with eight servers, every reported attempt and final verdict matched across all 21,892 IDs. Stock took 423.94 seconds, peaked at 42.26 GiB, and spent 80 seconds at or above 7.6 cores. The prototype took 358.68 seconds, peaked at 35.81 GiB, and spent 75 seconds at that threshold. [Second-pair outcomes and resource measurements](arms/default-8-r2-summary.json)

![Default-suite CPU and native worker activity with four, eight, and sixteen server slots](core-utilization.png)

The default-suite figure shows the preselected first pair at each cap (`default-{4,8,16}-r1-{stock,prototype}`). On the same eight performance cores, increasing the prototype from eight to sixteen servers raised mean CPU use from 6.09 to 6.45 cores but extended elapsed time from 359.07 to 408.31 seconds and raised peak commit from 36.17 to 55.12 GiB. Every final verdict matched stock at all three caps. At sixteen servers, stock needed a retry for the native unit that loads the latest replay.

![Generated-suite CPU and native worker activity with four, eight, and sixteen server slots](generated-core-utilization.png)

The generated-suite figure shows the first stock and prototype runs at each worker cap (`generated-{4,8,16}-r1-{stock,prototype}`). Every process tree used the same eight performance cores and normal Release retries. With four servers the prototype finished in 107.25 seconds against stock's 140.37. With sixteen servers stock finished in 63.21 seconds against the prototype's 69.88. Doubling the prototype's worker cap from eight to sixteen saved 3.08 seconds on this pair and increased peak tree commit from 13.59 to 26.41 GiB. Every final verdict matched at all three caps. At four servers, stock retried `replayContextLoadLatestReplay`. At sixteen, every first verdict matched.

Increasing concurrency also raised GPU memory occupancy on the default suite. With eight servers, RTX 4090 memory use reached 90% in one of 167 prototype samples and zero of 198 stock samples. With sixteen servers on the same cores, it reached that level in 40 of 190 prototype samples and 59 of 209 stock samples. These counters cover the whole device and were sampled roughly every two seconds. They identify periods of high occupancy. Establishing eviction, paging, or a particular worker waiting on memory requires additional telemetry.

## Scaling the hardware allocation

Each of these eight pairs used one worker per physical core. The one-core runs used one performance core. The sixteen-core runs used eight performance and eight efficiency cores. The mixed selection had 168 cases, the compiler selection had 6,133, the complete generated suite had 6,880, and the default suite had 21,892. Seven pairs had byte-identical per-case console ledgers, including every reported attempt and final verdict. The sixteen-core default pair differed on one case. Times are single observations on this workstation. [Per-run evidence for all eight pairs](physical-scaling/README.md) · [Mixed, compiler and generated ledger hashes](physical-scaling/mixed-compiler-generated.json)

| Suite | Physical cores and workers | Stock seconds | Prototype seconds | Mean cores, stock | Mean cores, prototype |
|---|---:|---:|---:|---:|---:|
| Mixed | 1 | 26.98 | 23.03 | 0.76 | 0.88 |
| Mixed | 16 | 11.86 | 8.05 | 3.72 | 5.51 |
| Compiler | 1 | 242.16 | 139.27 | 0.31 | 0.51 |
| Compiler | 16 | 20.07 | 25.65 | 5.73 | 4.62 |
| Generated | 1 | 512.05 | 386.44 | 0.59 | 0.77 |
| Generated | 16 | 56.07 | 57.50 | 8.43 | 8.32 |
| Default | 1 | 2519.98 | 2148.41 | 0.77 | 0.90 |
| Default (one differing final) | 16 | 383.26 | 306.05 | 7.92 | 10.01 |

With one worker on one performance core, the prototype saved 371.57 seconds (14.7%) on default. It spent 755 seconds at or above 95% CPU (35.1% of wall time), against 575 seconds for stock (22.8%). Peak process-tree commit was 12.20 GiB for the prototype and 12.65 GiB for stock. Both reported 20,647 passes, 233 failures and 1,012 ignored. Both complete case ledgers have SHA-256 `6e515c54a42d7f21314eec0ee00fef8f9e387981eb2d247a9dc1d256489f19d5`. The prototype tree exited within the grace period. Stock left two compiler helpers, `mspdbsrv.exe` and `vctip.exe`, which the external supervisor cleaned up. [One-core timings and cleanup counts](physical-scaling/progress.json)

On one core, the prototype spent 70 seconds of the generated run at or above 95% of its allocation. Stock spent 55 seconds there. With sixteen cores, neither runner reached 95% of its allocation in any five-second generated-suite bin.

## Why eight busy servers can leave cores idle

With history ordering, each of the first eight default-suite requests was a CUDA-labeled neural matrix-layout case. In the first two repetitions, all eight slots received their first request by 1.58 and 1.73 seconds from process launch. The first native reply arrived at 26.75 and 26.59 seconds. The tree used 7.84–7.94 cores in every five-second bin from seconds 5–25 across both runs. The long wait for the first reported result occurred while the workers were executing those expensive cases. In the first generated run, the initial eight slots started by 1.59 seconds and the first native reply arrived at 1.79 seconds. [Case IDs, dispatch and acknowledgement times, and CPU samples](scheduling/history-startup.json)

The scored default prototype had eligible CPU work queued while all eight slots were assigned for **307.13 of 359.07 seconds**. Free slots coincided with individually eligible work for only **0.138 slot-seconds**. Its 5,529 file groups took 332.55 seconds from first enqueue to last completion. Replaying longest-ready-first with their measured service costs and release times also took 332.55 seconds. Making all groups available at the start reduced the model to 320.11 seconds. The latter is a 12.44-second opportunity under fixed costs. Actual native contention can change those costs. All 17,879 pre-neural case IDs and their first and final signals matched stock. [Scored case and scheduling trace](arms/default-8-r1-prototype.zip) · [Feasible schedule calculation](../phase_model.py)

How much could a different dispatch order recover? At fixed release times each phase must run at least until its last released group can finish. It must also accommodate the total service time divided by the slot count, device work divided by the permit count, and all groups that require the same exclusive path. In the first eight-worker runs, the measured file phase finished within one millisecond of this lower bound on both suites. Summed across the four measured phases, the maximum time recoverable by reordering was 0.295 seconds on default and 0.128 seconds on generated, rounded up. These bounds hold the group durations, release timestamps and phase boundaries fixed. Earlier discovery, cheaper native calls and changes to startup or shutdown fall outside them. [Per-phase lower bounds, observed times and feasible schedules](scheduling/first-pair-phase-bounds.json)

The first eight-worker default run finished its 5,529 initial file groups 66 microseconds after the last group entered the queue and 40 microseconds after the last admission. The corresponding intervals for 4,248 generated groups were 4.149 and 4.130 milliseconds. The parent still ran for 26.22 seconds on default and 23.01 seconds on generated after the file phase finished. That interval includes native unit tests, deferred retries and shutdown. Extending the file queue at the end would address very little of it. [File-phase timestamps from the two native event traces](scheduling/first-pair-file-drain.json)

The generated suite showed a different limit during seconds 35–50. The producer queued 2,393 short groups and workers completed 2,356 native calls. The queue was empty for 14.944 of the 15 seconds. Native requests occupied only 2.26 of eight slots on average, and the whole tree averaged 0.39 cores. No single case occupied a native slot for more than 58 ms in the interval. The longest gap between enqueues was 62 ms. File discovery finished at 49.99 seconds. Here the producer was releasing roughly 160 groups per second and the workers usually took them immediately. GPU utilization averaged 0–1.5% in each five-second bin across seven device samples. The trace identifies limited ready work during this interval but cannot separate time spent reading directives from scheduling, I/O and other delays on the producer thread. [Window summary](scheduling/generated-file-window-summary.json) · [Per-case occupancy and queue depths](scheduling/generated-file-window.json.gz) · [Analysis script](../trace_analysis.py)

In the first prototype's default run, an eligible CPU job waited while all eight slots were assigned for 309.47 of 361.80 seconds. Eligible work coincided with only 0.139 idle slot-seconds. During seconds 250–255, native RPCs occupied 7.76 slots on average while the entire tree consumed 5.25 cores. Across the run, the coordinator spent about 1.34 cumulative worker-seconds writing requests, reading the remainder of replies and decoding JSON. Waiting for the first reply byte took 2,540 worker-seconds, including native tool execution. Increasing the queue depth alone would leave almost all that time in place. [First full-suite traces](first-candidate/README.md)

Selected CUDA tests did execute on the GPU. In a separate replay, the shader itself ran for 1.0–1.4 microseconds per case, explicit host synchronization took 12–23 ms, and module loading took 16–39 ms. The corresponding requests lasted 362–1,116 ms. Work inside the native call also includes host preparation and driver work. A separate pipe experiment preserved JSON-RPC framing and removed the idle polling delay on short requests. [Native server experiments](native-server/README.md)

With four worker slots and a single device permit, a separate functional control admitted two CPU groups while one device group held its permit and another waited. The trace reached four occupied slots and never exceeded one admitted device group. All 46 selected IDs, first attempts and final verdicts matched the stock ledger, including two intentional skips. This demonstrates that a queued device job can leave workers available for eligible CPU work. [Admission evidence](scheduling/permit-control.json) · [Raw trace and case ledger](scheduling/permit-control.zip)

## Correctness and recovery

The separate sixteen-physical-core default pair differed on one final verdict out of 21,892. Stock encountered a denied LLVM output write in `gh-7522`. It skipped file retries after 229 failures exceeded its Release limit of 16. The prototype wrote the expected four bytes and passed. This pair is excluded from equal-outcome runtime claims. [Case ledger, console excerpts and retained files](outputs/denied-write/README.md)

In the third eight-core default pair, stock failed one LLVM case after the native renderer reported a denied write to the output of `global-const-inline.slang`. Stock left an empty file. The prototype wrote the expected bytes and passed. Both sides passed that case in the first two pairs. The third pair contributes to the predeclared five-run time distribution and has different first and final verdicts. In six separate controls on `gh-7522`, the scored coordinator correctly failed both denied writes but lost the native error message seen on stock. [Run records and controlled errors](outputs/denied-write/README.md)

Two native units have a second shared-directory dependency. One snapshots the fixture's `*.dbg.spv` files while another creates and removes a debug sidecar. Holding the real writer's file across the reader's snapshots reproduced the full-suite stock assertion in three of three runs on stock and three of three on the scored prototype. A supplemental coordinator reserves that scan across both units. All 18 Windows and three Linux control pairs passed. Shared-fixture traces showed zero overlap between the two units. [Source, controlled runs and raw diagnostics](supervision/sidecar-interleaving/README.md)

- **Test isolation.** The coordinator reserves shared paths across production and consumption and keeps each file's directives ordered. Native depfiles and module hashes identify what the DXIL and SPIR-V consumers actually loaded. Three units sharing a replay directory serialize within a fixture and can run concurrently in independent fixtures. A deliberate FileCheck mismatch failed on both runners. The prototype also rejected ostensibly successful replies with a missing or stale output. [Module dependency controls](outputs/module-chain/summary.json) · [Replay, freshness and rollback](supervision/README.md)
- **Worker loss.** The final Windows and Linux builds at the scored checkpoint each passed 69 public-CLI supervision checks. These cover request loss, failed replay, cancellation, forced coordinator death, slow shutdown and unsolicited pipe output. The earlier coordinator that masked abnormal shutdown and the intermediate coordinator that cut healthy retirement short remain identified with their own evidence. [Supervision controls](supervision/README.md) · [Sixteen-server shutdown stress](shutdown-stress/README.md)
- **Detached Linux processes.** An additional fault test found that a child that started a new session survived forced coordinator death. A Linux-specific guardian fix passed all three detached-session repetitions and the repeated 69-control suite. The independent auditor verified that it had no surviving processes to kill. [Evidence and corrected Linux executable](supervision/README.md#linux-descendants-that-start-a-new-session)
- **Contradictory replies.** A worker double sent the native failure value with exit code 0 or the skip code. The scored Windows build acknowledged the reply and exited zero. A supplemental coordinator checked the native conversion, replayed once on a fresh worker and failed the case when the contradiction persisted. The corrected builds passed all 78 supervision checks on each operating system. [Exact sent result pairs and acknowledgements](supervision/result-consistency/README.md)
- **Native protocol errors.** Direct requests to the original Release server produced unframed stdout from two passing native units. One emitted 2,571 bytes before its reply, the other 138 bytes after its reply. The frozen coordinator treats those bytes as an infrastructure fault and preserves previously acknowledged verdicts. The unit print sites and compiler validation path identify targeted changes that preserve diagnostics. [Captured bytes and source paths](native-server/README.md#bytes-outside-the-json-rpc-response)
- **Retained files.** The first candidate and stock matched byte for byte on 13,807 of 13,872 changed files under `tests/`. The first pair with the scored candidate matched on 13,806 of 13,872. Four of its 66 differing files were compute buffers. Across eight measured runs, all 40 corresponding case outputs satisfied their native checks. Other controls identified embedded paths, equivalent module dumps and shared output paths with different last writers. Some retained-file differences remain unresolved. [Per-path evidence](outputs/default-control/README.md) · [Scored compute buffers](outputs/default-control/README.md#compute-buffers-in-the-scored-default-runs)
- **Generated Windows programs.** Thirteen tests produce executables beside the coordinator, outside the fixture. A stock–prototype–stock control rebuilt all 13 from an empty output set. All 39 executions produced the exact checked-in output, and each set of three PE images matched after normalizing identified linker metadata. [Program-by-program comparison](outputs/executable-programs/README.md)
- **Generated module.** Across 13 copies of the Slang module containing embedded SPIR-V, all bytes matched outside an eight-byte native declaration pointer serialized in the target-layout IR. This accounts for the binary mismatch in the first generated pair's selected test tree. [Decoded instructions, operands and retained modules](outputs/generated-fixture/README.md)
- **Native replay files.** Two passing native units on distinct prototype workers wrote one timestamped recording. The retained stream consists of the complete 93-byte stock filesystem recording followed by the last 62 bytes of the stock calculator recording. Its index points into a path-string length field, and the native decoder reports an invalid header despite exiting zero. This output-isolation defect blocks promotion of the scored build. Thirty-six of the 85 stock and 77 prototype default-root sessions matched byte for byte. All five sessions in the dedicated replay roots matched. [Retained bytes, original dispatch trace and native decoder output](outputs/generated-fixture/README.md#two-passing-units-wrote-one-replay-stream)

## Rollout decision for the scored executable

**Retain stock `slang-test` as the production gate.** The scored prototype can report two passing cases that wrote a corrupted replay stream. It also loses the native permission error on a denied output write. Both findings apply to the executable timed in the main experiment. Either can matter to an engineer investigating a failing build even when the final case counts match. The same-fixture rollback control switched to stock, passed a real native unit and preserved the deliberate FileCheck failure. [Replay splice](outputs/generated-fixture/README.md#two-passing-units-wrote-one-replay-stream) · [Denied-write controls](outputs/denied-write/README.md) · [Scored rollback logs and case results](supervision/final/native-controls.zip)

Before promoting a revised coordinator, verify concurrent native recorders claim distinct output directories, including sessions started within the same millisecond. Check the expected calls and indices in each recording, since the decoder can exit zero on a malformed stream. Repeat the denied-write control with an empty file and with preexisting passing bytes. Validate the deployable binary on both full suites and the supervisor fault controls. The timing results identify the specific binary measured in each run. [Native recorder and decoder evidence](outputs/generated-fixture/README.md) · [Timed executable identities](executables/README.md)

A supplemental Windows build now preserves the native permission error, including the LLVM output path, on both denied-write controls. It reproduced stock's verdict and retained bytes for writable files, locked empty files and locked files containing passing bytes. This addresses the observed diagnostic loss. Concurrent replay recording still needs its separate isolation fix. [Windows renderer evidence](supervision/native-stderr/README.md#native-renderer-on-windows)

The Windows test-server input change can be reviewed independently for stock. It preserves JSON-RPC framing and lets an idle server wait on its input pipe. In the single full default-suite pair using the diagnostic server, stock took 424.21 seconds with polling and 407.89 seconds with the blocking read. Both runs agreed on every first and final verdict. The three compiler-only pairs also agreed on all outcomes and had a median paired time ratio of 0.677. [Native-server results, protocol controls and reproduction](native-server/README.md#completed-pipe-comparison)

## Performance criteria

The prespecified performance thresholds are a 10% reduction in median default-suite wall time, at most 5% regression on generated tests, and at most 10% growth in peak tree memory. The primary comparison uses five paired repetitions per suite on eight cores with eight workers. The desired utilization is at least 7.6 cores in each five-second interval from launch through drain. The rollout decision also depends on explained first and final outcomes, required outputs, diagnostic integrity and cleanup. Rust comparisons require matching workloads and first and final outcomes. [Measurement and decision protocol](../PLAN.md#measurement-and-decision)
