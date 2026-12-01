# C++ and Rust runner comparison

**Initial review decision — retain C++ as the test gate.** Rust finished the Windows default suite sooner at all three worker limits. It also missed cases and changed verdicts. The complete generated suite ran slower with Rust. These observations measure the two implementations with their current coverage.

## Full Windows suites

The fixture revision was `783706505` and the measured Rust executable was `99cc0732a`. Both coordinators used the same Release native tools, warm OS caches, fresh fixtures and equal worker limits on a Core Ultra 9 285K with an RTX 4090. Elapsed time ends at coordinator exit. Memory is the peak committed memory of the entire Windows Job Object. Each row is one matched pair with normal retries.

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

A separate four-worker repetition of the same generated workload with the same frozen executables finished in 141.15 seconds with C++ and 130.07 seconds with persistent Rust. All 6,880 first and final verdicts agreed. The shorter eight- and sixteen-worker runs leave less elapsed time to recover a startup delay.

At 16 workers the default suite reported 21,892 native IDs and 21,844 Rust IDs. Rust omitted 73 native IDs, added 25 and changed 152 shared final verdicts. All 6,880 generated-suite final verdicts agreed at 16 workers, with one first-attempt difference. In a separate eight-worker default-suite round, stock C++, persistent Rust and Rust recycling after 128 cases took 420.10, 370.94 and 410.97 seconds. Their peak memory was 42.66, 41.02 and 33.43 GiB.

## CPU utilization over elapsed time

![CPU cores used and active native workers over elapsed seconds for stock C++ and Rust at four, eight and sixteen worker slots](core-utilization.png)

The profiles above disable outer retries. Each column gives both coordinators the same worker ceiling and access to all 24 logical CPUs. The top row measures CPU time across the process tree. The middle row samples workers on CPU. The bottom row counts worker groups that received CPU during each sampling interval.

At 8 and 16 workers the first recorded Rust dispatch came 34.1 and 30.5 seconds after launch. C++ already had a worker on CPU at 1.8 seconds. Four instrumented Rust runs spent 27.6–33.5 seconds reading, parsing and selecting files before dispatch. Later in the suite, the neural tests sustained more CPU work per outstanding request.

## Review scope

The trial exercises real compiler, graphics and unit workloads. The current evidence covers local Windows and WSL. Production hardware lanes and multi-revision flake rates remain unverified. A follow-up checker build matched all 16 targeted cases covering UTF-16 discovery, expected compute errors, stale readbacks and deliberate negative controls. The measurements above use the frozen trial binary.

[Runner design](design.md) · [Build and reproduce the comparisons](../README.md)
