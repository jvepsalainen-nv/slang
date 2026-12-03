# Blocking request reads on the Windows C++ test runner

The [subsequent correction and scheduling study](../rollout-corrections/README.md) fixes the two native sources of unframed stdout and exercises them in Debug and Release. The decision below records the behavior of the original blocking-input build.

**Rollout decision: keep stock as the production gate.** A passing native unit exposes a difference that the two already-failing full suites cannot show. With only `obfuscationWithSeparateDebug` selected, both coordinators reported one pass and cleaned up every descendant. Stock exited 0. The prototype exited 1 after the native worker emitted 138 bytes of size and build-ID diagnostics after the acknowledged JSON-RPC response. That would turn a clean CI selection red. Reserve worker stdout for framed replies, deliver these diagnostics through the native reporter, and repeat the clean exit control before promotion. The strict check protects against genuine protocol corruption. [Six focused stock/prototype controls](passing-stdout.json) · [Raw console, traces and exit status](passing-stdout.zip) · [Native sources of the bytes](../native-server/README.md#bytes-outside-the-json-rpc-response)

The `utf8Decode` control passed with exit 0 on both. Both coordinators failed the isolated `ValidateWithDownstreamCompiler` case, whose compiler emitted raw SPIR-V disassembly *before* a valid response. A worker launched directly reproduced both byte sequences without either coordinator. The isolated checks distinguish a pre-existing worker protocol defect from the additional failure signal produced by the prototype at shutdown.

All **36 full-suite invocations** finished. Across the five primary pairs at eight servers on eight physical cores, median default time fell from **430.59 to 347.35 s (19.3%)** and median generated time from **77.63 to 54.37 s (30.0%)**. Median peak tree commit fell from **42.22 to 37.85 GiB** on default and **14.17 to 12.94 GiB** on generated. Every primary pair met the per-pair 10% memory ceiling. [Measured pair ratios](rollout.json) · [One core per server](../matched-blocking/README.md) · [Application to the actual CI configurations](ci/README.md)

### Correctness and recovery

All eighteen stock/prototype pairs agreed on every final verdict and both exit codes. Default selected 21,892 IDs and generated selected 6,880. Each ID received exactly one final verdict. Three pairs differed on a first attempt that later passed: stock retried `replayContextLoadLatestReplay` in default eight-server repetition one and `SlangcSeparateDebugInfoOutput` in generated four-server repetition one. The prototype retried `lockFileSync` in default eight-server repetition five. [Default first repetition](default-8-r1/pair.json) · [Generated four-server pair](generated-4-r1/pair.json) · [Default fifth repetition](default-8-r5/pair.json)

Across nine generated prototype runs there were 36 transport faults. On each run, the same two generated cases lost their worker and lost the fresh worker on their single transport replay. Both retained their failure signal. Default recorded one worker loss while `lockFileSync` was outstanding in eight-server repetition four. Its fresh worker completed the request without changing the console verdict. This was separate from the outer test retry in repetition five. The prototype reported 32 shutdown faults involving unsolicited stdout across both suites. No prototype descendant remained at the supervisor grace check. Stock left 18 sampled `mspdbsrv.exe` and four `vctip.exe` processes at that check across its eighteen runs. Every process tree was empty after cleanup. [Generated worker events](generated-8-r1-prototype.zip) · [Default transport replay](default-8-r4-prototype.zip) · [Focused supervisor fault injections](faults.zip)

The focused supervisor tests injected 29 faults or control conditions under each of three seeds. All 87 invocations matched their expected outcomes and left no observed worker PID alive. Conditions included failed spawn and writes, malformed and oversized replies, wrong request IDs, cancelled and hung requests, stderr bursts, late stdout, post-acknowledgement death and orphaned descendants. Separate controls exercised locked and changed source reads, denied output writes, rollback and freshness checks, shared and private replay directories, and a module producer/consumer chain. [Supervisor injections](faults.zip) · [Source read failures and changed directives](read-control.zip) · [Denied writes](denied.zip) · [Replay and rollback controls](isolation.zip) · [Module chain](module-chain.zip)

## Fixed eight-core measurements

Each cell gives stock first and prototype second. At eight servers each metric is the median of five measurements per runner. At the other caps it is one pair. Positive time saved means a shorter prototype run. On default the prototype took 17.0–22.4% less elapsed time across the five primary pairs. On generated the reduction was 29.6–32.0%. The whole tree averaged 6.46 cores on primary generated. The prototype spent a median 18.5% of its generated run and 20.2% of its default run at or above 7.6 cores in time-weighted five-second bins. [Primary metrics and per-pair memory ratios](rollout.json)

| Primary repetition | Default stock / prototype (s) | Generated stock / prototype (s) |
|---:|---:|---:|
| 1 | [443.89 / 344.39](default-8-r1/pair.json) | [79.55 / 54.53](generated-8-r1/pair.json) |
| 2 | [421.52 / 349.86](default-8-r2/pair.json) | [77.63 / 54.37](generated-8-r2/pair.json) |
| 3 | [430.59 / 347.44](default-8-r3/pair.json) | [78.63 / 53.44](generated-8-r3/pair.json) |
| 4 | [424.22 / 347.06](default-8-r4/pair.json) | [77.32 / 53.93](generated-8-r4/pair.json) |
| 5 | [432.25 / 347.35](default-8-r5/pair.json) | [77.31 / 54.44](generated-8-r5/pair.json) |

### Default suite

| Servers | Wall time in seconds | Prototype time saved | Mean CPU cores | Peak tree memory in GiB | Seconds at ≥7.6 cores | Wall time at ≥7.6 cores |
|---:|---:|---:|---:|---:|---:|---:|
| [1](default-1-r1/pair.json) | 2,332.93 / 1,933.13 | +17.1% | 0.83 / 1.00 | 12.56 / 12.26 | 0.0 / 0.0 | 0.0 / 0.0% |
| [2](default-2-r1/pair.json) | 1,250.54 / 1,039.39 | +16.9% | 1.62 / 1.96 | 16.03 / 15.20 | 0.0 / 0.0 | 0.0 / 0.0% |
| [4](default-4-r1/pair.json) | 697.18 / 576.37 | +17.3% | 3.06 / 3.74 | 23.09 / 21.86 | 0.0 / 0.0 | 0.0 / 0.0% |
| [8](default-8-r1/pair.json) | 430.59 / 347.35 | +19.3% | 5.23 / 6.39 | 42.22 / 37.85 | 60.0 / 70.0 | 14.1 / 20.2% |
| [16](default-16-r1/pair.json) | 437.60 / 448.14 | -2.4% | 5.90 / 6.62 | 65.32 / 64.02 | 75.0 / 95.0 | 17.1 / 21.2% |

![Default utilization at 4, 8 and 16 servers on eight cores](default-core-utilization.png)

![Default utilization at 1 and 2 servers on eight cores](default-core-utilization-low-slots.png)

### Generated suite

| Servers | Wall time in seconds | Prototype time saved | Mean CPU cores | Peak tree memory in GiB | Seconds at ≥7.6 cores | Wall time at ≥7.6 cores |
|---:|---:|---:|---:|---:|---:|---:|
| [1](generated-1-r1/pair.json) | 514.40 / 309.00 | +39.9% | 0.64 / 1.07 | 2.99 / 2.86 | 0.0 / 0.0 | 0.0 / 0.0% |
| [2](generated-2-r1/pair.json) | 263.72 / 160.38 | +39.2% | 1.27 / 2.16 | 5.04 / 4.91 | 0.0 / 0.0 | 0.0 / 0.0% |
| [4](generated-4-r1/pair.json) | 142.90 / 87.38 | +38.9% | 2.50 / 4.21 | 7.84 / 7.35 | 0.0 / 0.0 | 0.0 / 0.0% |
| [8](generated-8-r1/pair.json) | 77.63 / 54.37 | +30.0% | 4.65 / 6.46 | 14.17 / 12.94 | 0.0 / 10.0 | 0.0 / 18.5% |
| [16](generated-16-r1/pair.json) | 62.89 / 55.73 | +11.4% | 6.22 / 6.51 | 23.55 / 25.31 | 0.0 / 10.0 | 0.0 / 17.9% |

![Generated utilization at 4, 8 and 16 servers on eight cores](generated-core-utilization.png)

![Generated utilization at 1 and 2 servers on eight cores](generated-core-utilization-low-slots.png)

The artifact audit checked 14,069 tracked fixture paths per pair and the retained native outputs. All 163 residual comparisons were classified. They include verified fixture or SDK paths in binaries, stock writer-order effects, shader float differences and unchecked array elements. All 18 pairs shared 142 normalized native recording payloads. The first eight-server default stock run emitted one additional ten-byte replay during its retry. No known damaged session signature or malformed index recurred. Each default arm emitted 13 SDK programs and each generated arm emitted none. Every scheduling audit passed its resource, dependency and case-accounting checks. The fixed matrix's smallest gap from a verified empty tree to the next timed launch was 7.63 s. [Residual comparisons by path](residual-evidence.jsonl.gz) · [Retained programs](native-programs.zip) · [Experimental intervals](intervals.json)

## What changed

The prototype launches its Windows native workers with `-blocking-stdin`. The worker parses any bytes already buffered. When a partial frame needs more bytes, its dedicated stdin reader blocks in Windows `ReadFile` until input arrives or the coordinator closes the pipe. Each worker retains its process boundary, JSON-RPC framing and native test execution. The coordinator still owns deadlines, retries and cleanup. Stock launches the native worker with its existing polling policy. [Worker launch](../../worker-process-win.cpp) · [Native reader](../../../test-server/test-server-main.cpp) · [Earlier wait diagnosis](../worker-waits/README.md)

The direct pipe control rotated three modes on the same cores. For an immediate follow-up request, median round-trip time was 15.95 ms on stock, 15.91 ms on the rebuilt server with polling and 0.28 ms with blocking reads. The control also exercised fragmented frames, queued requests, invalid input followed by valid input, EOF and truncation. These measurements isolate the transport change. The full-suite comparison includes the prototype's scheduler, bounded source reads and supervision. [Protocol control](pipe-control.zip)

Two earlier controlled experiments distinguish the other sources of speedup. At eight servers, bounded read-ahead reduced the generated run from 67.98 to 59.66 s with the same file-group order. At one server the coordinator still reads synchronously. In a separate eight-server trial, prioritizing the historically expensive eligible groups saved 27.83 s on default and added 4.92 s on generated. The pipe-only diagnostic reduced generated from 58.53 to 52.84 s on eight servers. These individual measurements came from different builds and cannot be summed. [Bounded reads](../source-reads/README.md) · [Scheduling control](../scheduling/README.md) · [Pipe wait control](../worker-waits/README.md)

Ordinary cases reuse native workers. A fully isolated request starts on a fresh worker. Read-ahead fetches source bytes in a bounded window. The coordinator consumes them in order and falls back to native reads after a failed read or changed modification time. Subtests retain their file order, shared declared outputs are reserved across groups and module consumers check producer hashes. Test isolation depends on those boundaries and on the declared resources of the tests. [Coordinator](../../coordinator.cpp) · [Artifact checks](../../artifacts.cpp)

When a worker dies with an outstanding request, the supervisor records its generation, PID, case, request ID, stage, exit status and last acknowledged case. It tears down the worker tree and can replay the unacknowledged request once on a fresh worker. A validated reply remains acknowledged across subsequent worker loss. A timeout, write failure or cancellation ends transport replay immediately. A persistent transport fault quarantines the case and fails the run. Cancellation stops new admission. Native Release retries for ordinary test failures are accounted for separately. [RPC state transitions](../../worker.cpp) · [Windows Job Object and pipe handling](../../worker-process-win.cpp) · [Fault injection evidence](faults.zip)

## Source and executable size

| What is counted | Stock | Blocking-read prototype | Increase |
|---|---:|---:|---:|
| Native test driver and headers | 14,421 lines | 14,614 lines | 193 lines |
| Independent coordinator and supervision | 0 | 2,430 lines | 2,430 lines |
| **Runner total** | **14,421 lines** | **17,044 lines** | **18.2%** |
| Runner and native test-server | 15,426 lines | 18,110 lines | 17.4% |
| Measured Windows runner executable | 1,860,096 bytes | 2,052,096 bytes | 10.3% |

With blank and comment-only lines excluded, stock has **10,580** runner code lines and the prototype has **13,050**, an increase of **2,470 (+23.3%)**. The prototype's native driver contains 10,764 code lines and its new coordinator directory contains 2,286. Including the test-server brings the totals to 11,290 and 13,816 (+22.4%). The count uses `cloc 2.02 --by-file --skip-uniqueness --json` on the same committed source and headers. [Per-file code, comment and blank counts](code-only-lines.json)

The prototype still compiles the stock driver for directive semantics, native expectations, retries and console reporting. The independent coordinator adds scheduling, bounded source read-ahead, output reservations and worker supervision. Counts cover maintained physical lines of C++ source and headers, including comments, blank lines and both operating-system implementations. They exclude Python, build files and common compiler libraries. The test-server gained 61 lines. [Per-file counts and exact revisions](code-size.json) · [Prototype build inputs](../../CMakeLists.txt)

## A stock output race at sixteen servers

The default 16-server pair reported identical first and final verdicts. Two retained files nevertheless showed why output isolation matters. The DXIL and SPIR-V generics tests both write `tests/library/export-library-generics.slang-module`, and the SPIR-V consumer imports that module. The prototype's retained module matched the successful native dump of the isolated stock SPIR-V producer. Its linked shader matched all 2,016 bytes of the stock SPIR-V producer/consumer run. Stock's retained module instead matched the DXIL producer's dump. Its 1,568-byte linked shader matched stock controls that compiled the DXIL module before the SPIR-V consumer or let the consumer read source without a compiled module. The two controls produced identical bytes, so the retained shader cannot distinguish those two execution histories. The native test checks compilation success in all three cases. [Stock directives, hashes and native module dumps](shared-library-control.json) · [Control fixtures, emitted modules, shaders and logs](shared-library-control.zip)

## Why sixteen servers slowed the prototype

The prototype ran the same request workload on default with eight and sixteen servers. Startup and the file phase grew from **320.50 to 420.43 s**, accounting for 99.93 s of the 103.75 s total increase in repetition one. Tree CPU work rose from **2,207 to 2,964 CPU-seconds**. Whole-tree peak commit grew from **37.85 to 64.02 GiB**. In the 20,191 matched non-neural file requests, the median request took 1.25 times as long at sixteen, and total overlapping request time rose from 1,485 to 4,352 worker-seconds. The 270 matched neural requests had a median ratio of 1.43. These measurements locate the penalty in native request service under higher concurrency. They do not distinguish time in OS scheduling, compiler caches, drivers and native tools inside each request. Median sampled whole-GPU busy was 16% at eight and 15% at sixteen. Host available memory stayed above 35 GiB in both runs. [Matched native requests, CPU and memory](oversubscription.json)

Generated behaved differently. Sixteen workers finished the file phase **0.92 s earlier** than eight, then spent **1.82 s longer** in the Slang unit phase and **0.31 s longer** in graphics units and drain. The resulting 55.73 s run was 1.20 s slower than the eight-server prototype and 7.16 s faster than sixteen-server stock. The phases use the first queued native unit from each registry as their boundary. This comparison uses one repetition at each cap. [Phase boundaries and CPU use](generated-phases.json)

With sixteen servers on the same eight physical cores, two additional default-suite controls used the frozen binaries. Compatible ordering with sixteen device permits took **438.66 s**, versus **448.14 s** with history ordering and **437.60 s** for stock. Its 21,892 case signals matched stock. Retaining history order and limiting device permits to eight took **385.85 s**, consumed **2,350 CPU-seconds** and peaked at **51.60 GiB**. That run also had a new final failure. The native worker reported permission denied opening the CUDA output for `tests/neural/mma-tiled-layout-test-single-warp.slang.8`; the retry produced no verdict and the runner reported the failure. The logs establish the failing operation but do not identify which process held the file. The two one-off controls show a larger timing response to device concurrency than to ordering on this workstation. The changed device ceiling and verdict preclude treating the faster diagnostic run as a matched rollout result. [Control metrics](oversubscription-controls.json) · [Raw control runs, worker events and case differences](oversubscription-controls.zip)

## What workers still wait for

In the preselected eight-server prototype runs, eligible CPU work and a free server coexisted for **0.092 s on generated** and **0.102 s on default**. Eligible CPU work waited while all eight servers held work for **39.79 s** and **311.26 s**, respectively. The file-group scheduling replay used the observed ready times, native service durations, permit limits and output reservations. Its feasible schedules took **30.813 s** for generated and **319.925 s** for default, within 0.001 s of the observed file-group spans. This agreement is conditional on the observed releases and costs. Moving all releases to the start in the model reduced the spans to **29.554 s** and **318.103 s**. Changing actual discovery, native request cost or contentions can change those bounds. [Trace windows, ready-queue waits and phase models](scheduling-headroom.json) · [Scheduling replay](../../../slang-test-cpp-review/phase_model.py)

A separate C++ diagnostic build timed the producer while it submitted the last 2,000 generated file groups. It recorded the time waiting to acquire the next source snapshot, rechecking its timestamp, preparing native directives, and submitting the group. The observations were buffered until the producer finished. Intersecting those intervals with the scheduler events isolates periods with an empty ready queue and at least one free server. At four servers, waiting for the next source occupied **2.23 of 2.40 s** of that gap. At eight it occupied **1.61 of 2.04 s**. At eight, timestamp revalidation, native preparation and submission accounted for 0.10, 0.16 and 0.17 s, respectively. The source wait includes reader scheduling and filesystem latency. [Measured intervals](submission-profile.json)

An exploratory pair at each cap doubled the maximum source readers while keeping the native server and device limits fixed. At four servers, eight readers reduced source-wait time in that gap from 2.39 to 0.13 s and full-suite time from 88.91 to 86.18 s. At eight servers, sixteen readers reduced that wait from 1.51 to 0.63 s and full-suite time from 53.84 to 53.55 s. That single 0.29 s full-suite difference gives little basis for increasing the production reader cap at eight servers. The rollout candidate uses at most eight readers. [Read-window comparisons](reader-window.json) · [Diagnostic source patches, raw timings, case differences and event logs](submission-profiles.zip)

## Trial protocol

Every process tree used one logical CPU on each of the same eight physical performance cores on the Windows workstation (job mask `0xc03c03`). A server cap of one or two still allowed the coordinator, the active native workers and their child processes to use those eight cores. The server and device caps were equal within each comparison. Both arms used the corrected compiler DLL, the same native unit registries, test fixtures at revision `783706505`, normal Release retries and shared warm OS and driver caches. Each invocation had fresh processes and an independently staged fixture. The prototype used the frozen history for the corresponding suite. A workstation-wide mutex serialized staging, measured runs, controls and full fixture audits. [Frozen binaries, histories and run order](matrix.json) · [Measured launch and verified cleanup intervals](intervals.json)

The eight-server result uses five paired repetitions per suite with alternating arm order. Each other cap uses one stock/prototype pair. The charts use the preselected first pair and elapsed seconds from runner launch. Blue is stock. Orange is the prototype. The top row measures CPU for the whole process tree. The other rows count native worker groups running at a scheduler snapshot and groups receiving at least 1 ms CPU since the previous snapshot. Peak memory is whole Windows job commit. The whole-device GPU readings include other workstation graphics activity. [Measurement harness](../../../slang-test-cpp-review/measure.py) · [Process-tree sampler](../../../slang-test-cpp-review/trial_sampler.py) · [Chart code](../../../slang-test-cpp-review/plot.py)

## Saved Rust reference

The saved Rust candidate previously took 358.31 s on default and 83.49 s on generated on eight physical cores. Compared with the current C++ prototype's preselected eight-server pair, default had 73 C++-only IDs, 25 Rust-only IDs, 151 different final signals on shared cases, and 48 different per-case dispatch sequences. A default efficiency comparison would mix different work. On generated, the two runs had all 6,880 IDs, first and final signals, and per-case RPC method sequences in common. C++ took 54.53 s in the current run. Those records do not establish identical native arguments or runtime binaries across the two studies. Stock is the contemporary head-to-head baseline. [Fresh ledger comparison with the saved Rust events](rust/summary.json) · [Earlier Rust controls](../rust/README.md)

## Reproduce locally

Run these commands from the C++ review checkout on the trial workstation with the recorded Release SDK, fixture checkout and saved scheduling histories. Use a fresh evidence root. The full matrix has 36 serial invocations. The program and replay audits use the retained SDK products and fresh fixture directories. The independent stock repetition in the retained-output comparison comes from the earlier corrected-runtime trial. [Run order and SDK capture](../../../slang-test-cpp-review/blocking_matrix.py) · [Pair audit](../../../slang-test-cpp-review/blocking_review.py) · [Performance and resource summaries](../../../slang-test-cpp-review/blocking_summary.py)

```powershell
$trial = 'tools/slang-test-cpp-review'
$src = '../slang'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
$history = '../output/cpp-runner/production-trial/v3'
$old = '../output/cpp-runner/replay-isolation'
$sdk = "$old/matched/Release/bin"
$out = '../output/cpp-runner/blocking-reproduction'
$review = "$out/review"
python -B "$trial/build.py" --bin $sdk --external "$src/external" --harness $harness --out "$out/build"
python -B "$trial/blocking_matrix.py" --source $src --harness $harness --baseline $sdk --calibration $history --out $out
python -B "$trial/blocking_review.py" --root $out --out $review --repo $src --harness $harness --historic $old
python -B "$trial/blocking_summary.py" $out $review
foreach ($suite in 'default','generated') {
    python -B "$trial/plot.py" "$out/arms" $suite "$review/$suite-core-utilization.png"
    python -B "$trial/plot.py" "$out/arms" $suite "$review/$suite-core-utilization-low-slots.png" --slots 1 2
}
```

The chart command uses ReportLab, PDFium and Pillow. The ZIP archives contain a member manifest with byte counts and SHA-256 digests. Run `python -B tools/slang-test-cpp-review/verify_archives.py` from the checkout to verify the published evidence offline. Each arm archive contains the full command, binary and harness hashes, console, case ledger, replay member hashes, changed fixture paths and CPU/GPU/memory samples. Prototype archives also include the coordinator's event stream. [Measured prototype executables](windows-executables.zip) · [Emitted native test programs](native-programs.zip) · [Archive inventory](../verification/all-archives.json)
