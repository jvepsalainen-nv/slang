# Independent C++ Slang test coordinator trial

Stock `slang-test` remains the production gate. The independent coordinator runs both complete suites through the original Release compiler, native test servers, unit registries, FileCheck and render tools. Its Windows executable for the final comparison has SHA-256 `322c49ec59c51c55bb04c36df63ff9aef40e4578a929ea972d64591bf0c5dec9`. The five paired repetitions per primary suite are in progress. [Executables](executables/README.md) · [Local reproduction](../README.md) · [Trial plan](../PLAN.md)

## What stock establishes

The initial stock baseline selected 21,892 IDs in the default suite and 6,880 in the generated suite. It reported one final verdict per ID. The default had 233 failures. The generated suite had 192 failures and 67 expected failures. Both processes exited 1. Parity therefore requires reproducing the selected cases, first attempts, retries and final failure signal. A lower failure count on its own cannot establish an improvement. [Case ledgers, time series and commands](baseline/README.md)

Every primary run uses eight physical performance cores on the same Windows workstation. Four, eight and sixteen server slots test the effect of worker concurrency at fixed CPU capacity. Separate one-core and sixteen-core observations change both the hardware allocation and the worker cap. The sixteen-core allocation includes eight efficiency cores. Windows Job Object peak commit measures the maximum committed memory across the process tree. [Stock topology and affinity](baseline/default/protocol.json) · [Early scaling controls](shutdown-stress/README.md)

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

## Worker count on eight physical cores

In the second default-suite pair with eight servers, every reported attempt and final verdict matched across all 21,892 IDs. Stock took 423.94 seconds, peaked at 42.26 GiB, and spent 80 seconds at or above 7.6 cores. The prototype took 358.68 seconds, peaked at 35.81 GiB, and spent 75 seconds at that threshold. [Second-pair outcomes and resource measurements](arms/default-8-r2-summary.json)

![Default-suite CPU and native worker activity with four, eight, and sixteen server slots](core-utilization.png)

The default-suite figure shows the preselected first pair at each cap (`default-{4,8,16}-r1-{stock,prototype}`). On the same eight performance cores, increasing the prototype from eight to sixteen servers raised mean CPU use from 6.09 to 6.45 cores but extended elapsed time from 359.07 to 408.31 seconds and raised peak commit from 36.17 to 55.12 GiB. Every final verdict matched stock at all three caps. At sixteen servers, stock needed a retry for the native unit that loads the latest replay.

![Generated-suite CPU and native worker activity with four, eight, and sixteen server slots](generated-core-utilization.png)

The generated-suite figure shows the first stock and prototype runs at each worker cap (`generated-{4,8,16}-r1-{stock,prototype}`). Every process tree used the same eight performance cores and normal Release retries. With four servers the prototype finished in 107.25 seconds against stock's 140.37. With sixteen servers stock finished in 63.21 seconds against the prototype's 69.88. Doubling the prototype's worker cap from eight to sixteen saved 3.08 seconds on this pair and increased peak tree commit from 13.59 to 26.41 GiB. Every final verdict matched at all three caps. At four servers, stock retried `replayContextLoadLatestReplay`. At sixteen, every first verdict matched.

Increasing concurrency also raised GPU memory occupancy on the default suite. With eight servers, RTX 4090 memory use reached 90% in one of 167 prototype samples and zero of 198 stock samples. With sixteen servers on the same cores, it reached that level in 40 of 190 prototype samples and 59 of 209 stock samples. These counters cover the whole device and were sampled roughly every two seconds. They identify periods of high occupancy. Establishing eviction, paging, or a particular worker waiting on memory requires additional telemetry.

## Scaling the hardware allocation

These six pairs each used one worker per physical core. The one-core runs used one performance core. The sixteen-core runs used eight performance and eight efficiency cores. Each stock/prototype pair had a byte-identical per-case console ledger, including every reported attempt and final verdict. The mixed selection had 168 cases, the compiler selection had 6,133, and the complete generated suite had 6,880. Times are single observations on this workstation. [Timings, commands, memory and ledger hashes](physical-scaling/mixed-compiler-generated.json)

| Suite | Physical cores and workers | Stock seconds | Prototype seconds | Mean cores, stock | Mean cores, prototype |
|---|---:|---:|---:|---:|---:|
| Mixed | 1 | 26.98 | 23.03 | 0.76 | 0.88 |
| Mixed | 16 | 11.86 | 8.05 | 3.72 | 5.51 |
| Compiler | 1 | 242.16 | 139.27 | 0.31 | 0.51 |
| Compiler | 16 | 20.07 | 25.65 | 5.73 | 4.62 |
| Generated | 1 | 512.05 | 386.44 | 0.59 | 0.77 |
| Generated | 16 | 56.07 | 57.50 | 8.43 | 8.32 |

On one core, the prototype spent 70 seconds of the generated run at or above 95% of its allocation. Stock spent 55 seconds there. With sixteen cores, neither runner reached 95% of its allocation in any five-second generated-suite bin.

## Why eight busy servers can leave cores idle

With history ordering, each of the first eight default-suite requests was a CUDA-labeled neural matrix-layout case. In the first two repetitions, all eight slots received their first request by 1.58 and 1.73 seconds from process launch. The first native reply arrived at 26.75 and 26.59 seconds. The tree used 7.84–7.94 cores in every five-second bin from seconds 5–25 across both runs. The long wait for the first reported result occurred while the workers were executing those expensive cases. In the first generated run, the initial eight slots started by 1.59 seconds and the first native reply arrived at 1.79 seconds. [Case IDs, dispatch and acknowledgement times, and CPU samples](scheduling/history-startup.json)

The scored default prototype had eligible CPU work queued while all eight slots were assigned for **307.13 of 359.07 seconds**. Free slots coincided with individually eligible work for only **0.138 slot-seconds**. Its 5,529 file groups took 332.55 seconds from first enqueue to last completion. Replaying longest-ready-first with their measured service costs and release times also took 332.55 seconds. Making all groups available at the start reduced the model to 320.11 seconds. The latter is a 12.44-second opportunity under fixed costs. Actual native contention can change those costs. All 17,879 pre-neural case IDs and their first and final signals matched stock. [Scored case and scheduling trace](arms/default-8-r1-prototype.zip) · [Feasible schedule calculation](../phase_model.py)

The generated suite showed a different limit during seconds 35–50. The producer queued 2,393 short groups and workers completed 2,356 native calls. The queue was empty for 14.944 of the 15 seconds. Native requests occupied only 2.26 of eight slots on average, and the whole tree averaged 0.39 cores. No single case occupied a native slot for more than 58 ms in the interval. The longest gap between enqueues was 62 ms. File discovery finished at 49.99 seconds. Here the producer was releasing roughly 160 groups per second and the workers usually took them immediately. GPU utilization averaged 0–1.5% in each five-second bin across seven device samples. The trace identifies limited ready work during this interval but cannot separate time spent reading directives from scheduling, I/O and other delays on the producer thread. [Window summary](scheduling/generated-file-window-summary.json) · [Per-case occupancy and queue depths](scheduling/generated-file-window.json.gz) · [Analysis script](../trace_analysis.py)

In the first prototype's default run, an eligible CPU job waited while all eight slots were assigned for 309.47 of 361.80 seconds. Eligible work coincided with only 0.139 idle slot-seconds. During seconds 250–255, native RPCs occupied 7.76 slots on average while the entire tree consumed 5.25 cores. Across the run, the coordinator spent about 1.34 cumulative worker-seconds writing requests, reading the remainder of replies and decoding JSON. Waiting for the first reply byte took 2,540 worker-seconds, including native tool execution. Increasing the queue depth alone would leave almost all that time in place. [First full-suite traces](first-candidate/README.md)

Selected CUDA tests did execute on the GPU. In a separate replay, the shader itself ran for 1.0–1.4 microseconds per case, explicit host synchronization took 12–23 ms, and module loading took 16–39 ms. The corresponding requests lasted 362–1,116 ms. Work inside the native call also includes host preparation and driver work. A separate pipe experiment preserved JSON-RPC framing and removed the idle polling delay on short requests. [Native server experiments](native-server/README.md)

With four worker slots and a single device permit, a separate functional control admitted two CPU groups while one device group held its permit and another waited. The trace reached four occupied slots and never exceeded one admitted device group. All 46 selected IDs, first attempts and final verdicts matched the stock ledger, including two intentional skips. This demonstrates that a queued device job can leave workers available for eligible CPU work. [Admission evidence](scheduling/permit-control.json) · [Raw trace and case ledger](scheduling/permit-control.zip)

## Correctness and recovery

The separate sixteen-physical-core default pair differed on one final verdict out of 21,892. Stock encountered a denied LLVM output write in `gh-7522`. It skipped file retries after 229 failures exceeded its Release limit of 16. The prototype wrote the expected four bytes and passed. This pair is excluded from equal-outcome runtime claims. [Case ledger, console excerpts and retained files](outputs/denied-write/README.md)

Two native units have a second shared-directory dependency. One snapshots the fixture's `*.dbg.spv` files while another creates and removes a debug sidecar. Holding the real writer's file across the reader's snapshots reproduced the full-suite stock assertion in three of three runs on stock and three of three on the scored prototype. A supplemental coordinator reserves that scan across both units. All 18 Windows and three Linux control pairs passed. Shared-fixture traces showed zero overlap between the two units. [Source, controlled runs and raw diagnostics](supervision/sidecar-interleaving/README.md)

- **Test isolation.** The coordinator reserves shared paths across production and consumption and keeps each file's directives ordered. Native depfiles and module hashes identify what the DXIL and SPIR-V consumers actually loaded. Three units sharing a replay directory serialize within a fixture and can run concurrently in independent fixtures. A deliberate FileCheck mismatch failed on both runners. The prototype also rejected ostensibly successful replies with a missing or stale output. [Module dependency controls](outputs/module-chain/summary.json) · [Replay, freshness and rollback](supervision/README.md)
- **Worker loss.** The final Windows and Linux builds at the scored checkpoint each passed 69 public-CLI supervision checks. These cover request loss, failed replay, cancellation, forced coordinator death, slow shutdown and unsolicited pipe output. The earlier coordinator that masked abnormal shutdown and the intermediate coordinator that cut healthy retirement short remain identified with their own evidence. [Supervision controls](supervision/README.md) · [Sixteen-server shutdown stress](shutdown-stress/README.md)
- **Detached Linux processes.** An additional fault test found that a child that started a new session survived forced coordinator death. A Linux-specific guardian fix passed all three detached-session repetitions and the repeated 69-control suite. The independent auditor verified that it had no surviving processes to kill. [Evidence and corrected Linux executable](supervision/README.md#linux-descendants-that-start-a-new-session)
- **Native protocol errors.** Direct requests to the original Release server produced unframed stdout from two passing native units. One emitted 2,571 bytes before its reply, the other 138 bytes after its reply. The frozen coordinator treats those bytes as an infrastructure fault and preserves previously acknowledged verdicts. The unit print sites and compiler validation path identify targeted changes that preserve diagnostics. [Captured bytes and source paths](native-server/README.md#bytes-outside-the-json-rpc-response)
- **Retained files.** In the first default pair, 13,807 of 13,872 changed outputs matched byte for byte. Follow-up controls identified embedded paths, equivalent module dumps, and shared output paths with different last writers. Some differences still lacked proof of semantic equivalence, including artifacts that varied across stock runs. [Per-path evidence](outputs/default-control/README.md)
- **Generated Windows programs.** Thirteen tests produce executables beside the coordinator, outside the fixture. A stock–prototype–stock control rebuilt all 13 from an empty output set. All 39 executions produced the exact checked-in output, and each set of three PE images matched after normalizing identified linker metadata. [Program-by-program comparison](outputs/executable-programs/README.md)
- **Native replay files.** The first generated-suite pair left 85 timestamped sessions in the default replay root on stock and 77 on the prototype. Thirty-six complete sessions matched byte for byte after accounting for timestamped directory names. All five sessions in the two dedicated replay test roots matched. The remaining default-root differences are unresolved. [Whole-fixture manifests and replay comparison](outputs/generated-fixture/README.md)

## Decision criteria

The prespecified performance thresholds are a 10% reduction in median default-suite wall time, at most 5% regression on generated tests, and at most 10% growth in peak tree memory. The primary comparison uses five paired repetitions per suite on eight cores with eight workers. The desired utilization is at least 7.6 cores in each five-second interval from launch through drain. The rollout decision also depends on explained first and final outcomes, required outputs, diagnostic integrity and cleanup. Rust comparisons require matching workloads and first and final outcomes. [Measurement and decision protocol](../PLAN.md#measurement-and-decision)
