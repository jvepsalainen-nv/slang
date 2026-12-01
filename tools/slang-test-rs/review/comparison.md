# C++ and Rust runner comparison

**Initial review decision — retain C++ as the test gate.** Rust finished the Windows default suite sooner at all three worker limits. It also missed cases and changed verdicts. On the generated documentation suite, Rust finished sooner at four workers and later at eight and sixteen workers.

## Full Windows suites

The fixture revision was `783706505` and the measured Rust executable was `99cc0732a`. Both coordinators used the same Release native tools, warm OS caches, fresh fixtures and equal worker limits on a Core Ultra 9 285K with an RTX 4090. Elapsed time ends at coordinator exit. Memory is the peak committed memory of the entire Windows Job Object. Each row is one matched pair with normal retries.

The timed Rust command also recorded a per-case event ledger so reviewers can reconcile dispatches, retries and final verdicts. In each generated run the ledger was 11.21 MiB, alongside a 0.72 MiB console log. The native console log was 0.95 MiB. Elapsed time includes that reporting work. Its separate cost was not measured. Rust opens the ledger after reading and selecting the source files.

| Suite | Worker limit | C++ elapsed (s) | Rust elapsed (s) | Rust vs. C++ elapsed | C++ peak (GiB) | Rust peak (GiB) |
|---|---:|---:|---:|---:|---:|---:|
| Default and units | 4 | 705.56 | 596.46 | −15.5% | 24.93 | 22.23 |
| Default and units | 8 | 423.65 | 361.72 | −14.6% | 42.47 | 41.04 |
| Default and units | 16 | 409.88 | 339.83 | −17.1% | 70.97 | 64.96 |
| Generated documentation tests and native units | 8 | 81.02 | 91.39 | +12.8% | 12.80 | 13.26 |
| Generated documentation tests and native units | 16 | 56.19 | 68.91 | +22.6% | 22.90 | 23.47 |

The generated-suite command selects `docs/generated/tests`, uses its nightly expected-failure list, and also runs the two registered native unit-test modules. Both runners finished this workload sooner at 16 workers than at 8. Rust took 10.37 seconds longer than C++ at 8 workers and 12.72 seconds longer at 16.

The generated workload contains 6,063 file-based cases and 817 native units. Both coordinators called the same native tools. The Windows sampler recorded the first interval in which at least half the worker pool received CPU. Splitting each elapsed time at that common milestone shows where the gap arose.

| Worker limit | C++ to half the pool active (s) | Rust to half the pool active (s) | C++ from milestone to exit (s) | Rust from milestone to exit (s) |
|---|---:|---:|---:|---:|
| 8 | 0.52 | 19.19 | 80.50 | 72.20 |
| 16 | 0.79 | 25.76 | 55.40 | 43.15 |

Rust recorded its first test dispatch at approximately 18.9 and 25.5 seconds respectively. The frozen prototype reads and selects every file before dispatch. C++ workers can read and execute files concurrently. Rust finished the remainder sooner at both limits. Each pair is a single observation with roughly 250 ms worker samples. The milestone includes worker startup and does not measure individual compiler calls. At unchanged subsequent throughput, cutting startup by 10.37 or 12.72 seconds respectively would close the observed gap.

The instrumented eight-worker default-suite run with the repaired serial reader spent 29.58 of 31.56 seconds of measured setup reading, parsing and selecting files. The directory walk took 0.013 seconds, backend detection took 0.25 seconds and render API probes took 1.63 seconds. These timings come from the default suite. The generated-suite rows above measure first dispatch and whole-run elapsed time. The parallel-reader build divides the sorted paths across readers, then waits for all readers before launching test work. Reordering the resulting files takes place after discovery.

The process-tree samples show why the startup trace looks flat. At 28.93 seconds into that default-suite run the tree had accumulated only 0.77 CPU seconds, and no native worker had appeared in any sample. The pinned default tree contains 5,971 candidate source files totaling 9.34 MiB. The generated tree contains 4,258 totaling 5.58 MiB. The serial reader opens each candidate separately. Most of the observed discovery interval elapsed off CPU. The samples do not distinguish filesystem latency, host scheduling or other sources of waiting.

A separate four-worker repetition of the same generated workload with the same frozen executables finished in 141.15 seconds with C++ and 130.07 seconds with persistent Rust. All 6,880 first and final verdicts agreed. The shorter eight- and sixteen-worker runs leave less elapsed time to recover a startup delay.

The four-worker generated-suite replay with the repaired serial reader measured discovery directly. Reading, parsing and selecting 4,258 files took **17.22 seconds** and render API probes took **1.64 seconds**. At 16.92 seconds, before the probes, the tree had accumulated **0.58 CPU seconds** and the sampler had seen no native worker. C++ finished in **139.52 seconds** at **8.20 GiB** peak and Rust in **124.44 seconds** at **7.94 GiB**. Both reported 6,603 passes, 67 expected failures, 18 ignores and 192 failures. All 6,880 first and final verdicts agreed.

![Generated documentation tests and native units on Windows. The CPU and worker traces show the serial Rust discovery interval at four, eight and sixteen workers.](generated-core-utilization.png)

The retained outputs provide another check on the generated comparison. At sixteen workers the two debug IR transcripts for `debug-info-skipped-for-synthesized-member-init` matched across all 10,347 lines after accounting for line endings and the escaped absolute fixture paths. One shared binary output, `embed-downstream-ir-spirv.slang-module`, differed at three bytes. That same four-byte region also varied between independent stock C++ runs. Across seven retained module files from the 4-, 8- and 16-worker comparisons, every byte outside that region agreed. The field’s meaning is unverified. Each runner also left two output paths absent from the other fixture.

At 16 workers the default suite reported 21,892 native IDs and 21,844 Rust IDs. Rust omitted 73 native IDs, added 25 and changed 152 shared final verdicts. All 6,880 generated-suite final verdicts agreed at 16 workers, with one first-attempt difference. In a separate eight-worker default-suite round, stock C++, persistent Rust and Rust recycling after 128 cases took 420.10, 370.94 and 410.97 seconds. Their peak memory was 42.66, 41.02 and 33.43 GiB.

## Workload and worker-lifetime controls

The compiler-only control selected 6,133 case IDs across the default tree and disabled outer retries in both runners. All six Rust runs selected the same IDs as C++, dispatched only the native `slangc` tool, and differed on five first and final verdicts. The table shows median coordinator elapsed time over two paired repetitions. Between eight and sixteen slots, C++ saved 15.05 seconds and Rust saved 9.71 seconds.

| Worker slots | C++ (s) | Rust with serial discovery (s) |
|---|---:|---:|
| 4 | 62.06 | 48.48 |
| 8 | 34.26 | 32.65 |
| 16 | 19.21 | 22.94 |

A separate four-worker control ran 168 mixed-target autodiff cases. All 168 passed in every one of the 20 invocations. Across five repetitions, persistent C++ and Rust took median times of **9.41 and 7.88 seconds**. Recycling Rust workers in four-case batches raised this to **16.58 seconds** and reduced peak job memory from **10.05 to 7.22 GiB**. Launching independent C++ runners on file-preserving batches took **26.95 seconds** and peaked at **9.03 GiB**. Frequent recycling traded throughput for lower memory on this workload.

## First launch with empty private caches

Each runner received fresh fixtures and its own empty temporary, CUDA, GL and XDG directories. The OS page cache and other driver caches retained host state. The Windows default suite ran once per arm with eight worker slots in the order C++, bounded Rust, persistent Rust. These runs used the frozen candidate with serial discovery.

| Runner | Coordinator elapsed (s) | Elapsed through verified child cleanup (s) | Peak job memory (GiB) | Final IDs | Shared final verdict differences vs. C++ |
|---|---:|---:|---:|---:|---:|
| Stock C++ | 446.86 | 461.88 | 42.39 | 21,892 | — |
| Rust, persistent | 379.43 | 379.43 | 41.41 | 21,844 | 151 |
| Rust, recycling after 128 cases at file boundaries | 432.79 | 432.79 | 34.98 | 21,844 | 152 |

Persistent Rust returned 67.42 seconds sooner than C++ in this pair. Recycling used 6.43 GiB less peak memory than persistent Rust and added 53.36 seconds. Both Rust modes omitted 73 native IDs and added 25. All three invocations exited with status 1.

The WSL first-launch run selected CPU and LLVM with the same eight-slot limit and empty private directories. Stock C++, persistent Rust and bounded Rust returned in **70.89, 46.99 and 49.91 seconds**. Their cgroup memory peaks were **9.29, 6.40 and 5.82 GiB**, including charged file cache. Each process tree was empty at exit. Both Rust arms omitted 34 native IDs, added 25 and changed 163 shared final verdicts. Windows commit and Linux cgroup memory use different accounting.

## CPU utilization over elapsed time

![CPU cores used and active native workers over elapsed seconds for stock C++ and Rust at four, eight and sixteen worker slots](core-utilization.png)

The profiles above disable outer retries. Each column gives both coordinators the same worker ceiling and access to all 24 logical CPUs. The top row measures CPU time across the process tree. The middle row samples workers on CPU. The bottom row counts worker groups that received CPU during each sampling interval.

At 8 and 16 workers the first recorded Rust dispatch came 34.1 and 30.5 seconds after launch. C++ already had a worker on CPU at 1.8 seconds. Four instrumented Rust runs spent 27.6–33.5 seconds reading, parsing and selecting files before dispatch. Later in the suite, the neural tests sustained more CPU work per outstanding request.

At 16 slots, Rust averaged **15.91 outstanding requests and 9.01 CPU cores** between 50 and 150 seconds. The pool had almost no empty slots during that interval. From 200 to 250 seconds it averaged **15.98 outstanding requests and 15.00 CPU cores**, with neural tests accounting for 73% of request time. From 250 to 300 seconds outstanding requests fell to 5.07. Earlier in the run, much of the occupied worker time includes waits inside native requests. Near the end, starting long files earlier could keep more workers busy.

In the separate 339.83-second normal-retry run, a scheduling model retained the measured request durations, sequential work within a file and file/unit/retry phase boundaries. It estimated **260.2 seconds** for the native request phases with idealized scheduling, or **292.4 seconds** including the observed 32.2-second startup. That estimate assumes native request costs stay fixed when the schedule changes. The measured costs rose with concurrency, which limits extrapolation from four- or eight-worker traces.

An earlier experiment scheduled long files from anywhere in the default suite first. At 16 workers this cut total runtime in two repetitions. It also delayed completion of the 17,857 cases in files sorted before the neural directory. The table measures when every case in that fixed set had a first disposition, including ignored cases. This distinction matters when interpreting an early rise in CPU use.

| 16-worker Rust run | Original order, whole run (s) | History order, whole run (s) | Original order, all pre-neural first dispositions since first dispatch (s) | History order, same dispositions since first dispatch (s) |
|---|---:|---:|---:|---:|
| Repetition 1 | 339.75 | 316.32 | 158.69 | 246.35 |
| Repetition 2 | 337.45 | 292.92 | 169.98 | 227.95 |

The follow-up scheduling trial keeps files on their original side of the neural directory. It measures elapsed time to complete the same early cases alongside utilization and whole-suite time.

Both earlier history-order runs also overlapped compiler requests from two files writing the same target-specific Slang module. The corresponding original-order 16-worker runs executed those module producers in sequence. Both producers passed in both orders. Their verdicts alone cannot establish that their consumers imported the intended artifact. [Scheduler design and affected paths](design.md)

## Review scope

The trial exercises real compiler, graphics and unit workloads. The current evidence covers local Windows and WSL. Production hardware lanes and multi-revision flake rates remain unverified. A follow-up checker build matched all 16 targeted cases covering UTF-16 discovery, expected compute errors, stale readbacks and deliberate negative controls. The measurements above use the frozen trial binary.

The eight-worker full Windows replay verified the fixes on two UTF-16 sources and all eight routes of `update-failure-propagates`. The repaired runner preserved the ordered manifest records of the original 21,844 cases and added the two encoding cases. One additional native unit, `ValidateWithDownstreamCompiler`, also regained agreement in this run. Its worker-output failure has varied between runs, so it remains a separate reliability issue.

| Eight-worker replay | Elapsed (s) | Peak job memory (GiB) | Final IDs | Failed | Explicit implementation gaps |
|---|---:|---:|---:|---:|---:|
| Stock C++ | 422.22 | 42.90 | 21,892 | 233 | — |
| Rust with checker repairs and serial discovery | 353.79 | 41.47 | 21,846 | 238 | 144 |

The repaired runner still omitted 71 native IDs, added 25 and differed on 143 shared final verdicts. Both commands exited with status 1. This comparison uses serial discovery and isolates the checker build from the parallel-startup experiment.

Of the 71 missing IDs, C++ passed 31 and ignored 40. Among the 143 shared verdict differences, C++ passed all 143. Rust reported an explicit migration gap for 137, failed five and ignored one. Language-server tests account for 81 of those gaps, SPIR-V debugger tests for 28 and executable tests for 13. These counts come from the per-ID final verdict ledger for this pair.

The five failures involved an unpaired surrogate in a worker reply, a preprocessing diagnostic transcript, selection of an architecture-specific reflection baseline, non-UTF-8 diagnostic text and reflection JSON. Rust also ignored directive 1 in `fallthrough-target-legalization.slang`, which C++ passed. The runner must reproduce these signals before replacing the C++ gate. The full-suite elapsed-time advantage includes work Rust omitted or marked as a gap.

[Runner design](design.md) · [Build and reproduce the comparisons](../README.md)
