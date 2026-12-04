# Default Slang suite at matched physical cores and test servers

**10 of 10 three-way comparisons audited.** Each row uses fresh Windows x64 stock, independent prototype and fully ported stock runs. The two scheduled variants use the same history and worker. Each side uses the same compiler, native unit modules, test selection and normal build-specific test options within its row. One timing per side and count. The 16-core setting uses eight performance and eight efficiency cores. All smaller settings use performance cores.

| Build | Cores / servers | Stock s | Prototype s | Port s | Port time reduction vs stock | Port time reduction vs prototype | Stock / prototype / port mean cores | Stock / prototype / port peak GiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Release | 1 / 1 | 2748.39 | 2179.72 | 2288.92 | 16.7% | -5.0% | 0.78 / 0.91 / 0.90 | 12.52 / 12.05 / 12.12 |
| Release | 2 / 2 | 1300.05 | 1303.56 | 1260.17 | 3.1% | 3.3% | 1.53 / 1.79 / 1.79 | 15.94 / 17.44 / 15.10 |
| Release | 4 / 4 | 740.14 | 736.19 | 739.70 | Different attempts | Different attempts | 2.98 / 3.54 / 3.53 | 22.59 / 23.50 / 21.46 |
| Release | 8 / 8 | 430.65 | 356.21 | 352.88 | 18.1% | 0.9% | 5.22 / 6.28 / 6.32 | 42.02 / 37.79 / 34.63 |
| Release | 16 / 16 | 415.53 | 336.66 | 337.10 | Different attempts | -0.1% | 7.87 / 10.31 / 10.37 | 65.08 / 56.56 / 52.19 |
| Debug | 1 / 1 | 14104.91 | 13034.13 | 13128.04 | Transport fault observed | Transport fault observed | 0.94 / 0.98 / 0.98 | 12.97 / 12.30 / 12.32 |
| Debug | 2 / 2 | 6995.93 | 7064.06 | 7272.71 | Transport fault observed | Transport fault observed | 1.87 / 1.95 / 1.95 | 15.47 / 15.97 / 15.25 |
| Debug | 4 / 4 | 3741.28 | 4149.51 | 4175.51 | Different attempts | Different attempts | 3.69 / 3.91 / 3.90 | 24.44 / 22.33 / 25.11 |
| Debug | 8 / 8 | 1968.83 | 1796.94 | 1776.02 | Transport fault observed | Transport fault observed | 6.98 / 7.58 / 7.64 | 35.89 / 31.68 / 33.07 |
| Debug | 16 / 16 | 1725.66 | 1171.61 | 1426.85 | Different attempts | Different attempts | 9.67 / 13.75 / 11.61 | 60.98 / 50.29 / 50.65 |

## Cases and native outputs

Counts below compare stock with the prototype and the port, respectively. A case difference includes the full sequence of pending and final reports. Output archives include both normalized recording payloads and the retained fixture changes. Timings with any workload differences need to be interpreted alongside those differences.

| Build and cores | Unique cases, stock / prototype / port | Failed, stock / prototype / port | Different case histories, prototype / port | Different programs, prototype / port | Matching recordings, prototype / port (stock total) | Survivors at grace, stock / prototype / port |
|---|---:|---:|---:|---:|---:|---:|
| [Release 1](release-1c-1s.json) | 21892 / 21892 / 21892 | 233 / 233 / 233 | 0 / 0 | 0 / 0 | 142 / 142 (142) | 2 / 0 / 0 |
| [Release 2](release-2c-2s.json) | 21892 / 21892 / 21892 | 233 / 233 / 233 | 0 / 0 | 0 / 0 | 142 / 142 (142) | 2 / 0 / 0 |
| [Release 4](release-4c-4s.json) | 21892 / 21892 / 21892 | 233 / 233 / 233 | 0 / 1 | 0 / 0 | 142 / 142 (142) | 2 / 0 / 0 |
| [Release 8](release-8c-8s.json) | 21892 / 21892 / 21892 | 233 / 233 / 233 | 0 / 0 | 0 / 0 | 142 / 142 (142) | 1 / 0 / 0 |
| [Release 16](release-16c-16s.json) | 21892 / 21892 / 21892 | 234 / 233 / 233 | 1 / 1 | 0 / 0 | 142 / 142 (142) | 1 / 0 / 0 |
| [Debug 1](debug-1c-1s.json) | 21895 / 21895 / 21895 | 240 / 240 / 240 | 0 / 0 | 0 / 0 | 142 / 142 (142) | 1 / 0 / 0 |
| [Debug 2](debug-2c-2s.json) | 21895 / 21895 / 21895 | 240 / 240 / 240 | 0 / 0 | 0 / 0 | 142 / 142 (142) | 3 / 0 / 0 |
| [Debug 4](debug-4c-4s.json) | 21895 / 21895 / 21895 | 240 / 240 / 240 | 0 / 1 | 0 / 0 | 142 / 142 (142) | 2 / 0 / 0 |
| [Debug 8](debug-8c-8s.json) | 21895 / 21895 / 21895 | 240 / 240 / 240 | 0 / 0 | 0 / 0 | 142 / 142 (142) | 2 / 0 / 0 |
| [Debug 16](debug-16c-16s.json) | 21895 / 21895 / 21895 | 247 / 247 / 247 | 0 / 2 | 0 / 0 | 142 / 142 (142) | 2 / 0 / 0 |

## Native work performed

Two identical final failures can have different retry histories. Each RPC comparison preserves the native method, attempt number and transport replay number in order within a case. Stock's own console identifies the file retry decision.

| Build and cores | Stock file retry decision | Native calls, prototype / port | Cases with different call sequences | Files issuing a second attempt, prototype / port |
|---|---|---:|---:|---:|
| Release 1 | Too many failed tests for retry(228) - setting all to failed | 21,278 / 21,278 | 0 | 0 / 0 |
| Release 2 | Too many failed tests for retry(228) - setting all to failed | 21,278 / 21,278 | 0 | 0 / 0 |
| Release 4 | Too many failed tests for retry(228) - setting all to failed | 21,278 / 21,279 | 1 | 0 / 0 |
| Release 8 | Too many failed tests for retry(228) - setting all to failed | 21,278 / 21,278 | 0 | 0 / 0 |
| Release 16 | Too many failed tests for retry(229) - setting all to failed | 21,278 / 21,278 | 0 | 0 / 0 |
| Debug 1 | Too many failed tests for retry(235) - setting all to failed | 21,283 / 21,283 | 0 | 0 / 0 |
| Debug 2 | Too many failed tests for retry(235) - setting all to failed | 21,283 / 21,283 | 0 | 0 / 0 |
| Debug 4 | Too many failed tests for retry(235) - setting all to failed | 21,283 / 21,284 | 1 | 0 / 0 |
| Debug 8 | Too many failed tests for retry(235) - setting all to failed | 21,283 / 21,283 | 0 | 0 / 0 |
| Debug 16 | Too many failed tests for retry(242) - setting all to failed | 21,283 / 21,283 | 0 | 0 / 0 |

## Process supervision and GPU activity

The stock column counts native RPC diagnostic lines, including replies that timed out while the worker was alive. The scheduled runners record supervisor events directly. Their evidence files identify each affected case. GPU values are device-wide NVML samples for the RTX 4090. They include other GPU clients and cannot identify why a particular worker waited.

| Build and cores | Stock RPC diagnostics | Supervisor faults, prototype / port | Processes after cleanup, stock / prototype / port | Median GPU busy, stock / prototype / port | Peak GPU busy, stock / prototype / port |
|---|---:|---:|---:|---:|---:|
| Release 1 | 0 | 0 / 0 | 0 / 0 / 0 | 1% / 1% / 1% | 56% / 24% / 29% |
| Release 2 | 0 | 0 / 0 | 0 / 0 / 0 | 1% / 0% / 0% | 43% / 38% / 47% |
| Release 4 | 0 | 0 / 0 | 0 / 0 / 0 | 2% / 1% / 2% | 56% / 50% / 51% |
| Release 8 | 0 | 0 / 0 | 0 / 0 / 0 | 11% / 14% / 14% | 77% / 72% / 89% |
| Release 16 | 0 | 0 / 0 | 0 / 0 / 0 | 13.5% / 20% / 22% | 72% / 63% / 97% |
| Debug 1 | 7 | 7 / 7 | 0 / 0 / 0 | 0% / 0% / 0% | 57% / 100% / 36% |
| Debug 2 | 7 | 7 / 7 | 0 / 0 / 0 | 0% / 0% / 0% | 36% / 32% / 50% |
| Debug 4 | 7 | 7 / 7 | 0 / 0 / 0 | 0% / 0% / 0% | 41% / 47% / 43% |
| Debug 8 | 7 | 7 / 7 | 0 / 0 / 0 | 0% / 1% / 0% | 53% / 59% / 55% |
| Debug 16 | 14 | 14 / 14 | 0 / 0 / 0 | 1% / 0% / 0% | 74% / 67% / 72% |

## Scaling from one physical core

The observed elapsed-time ratio divides each implementation's one-core time by its time at the listed count. The ratio includes any differences in retries, failures and native work as concurrency changes. CPU utilization uses whole-tree CPU seconds divided by wall time and allocated physical cores. The workstation combines two core types at sixteen, so linear scaling from sixteen performance cores is a hypothetical reference.

| Build | Cores | Observed elapsed-time ratio, stock / prototype / port | Allocated CPU used, stock / prototype / port |
|---|---:|---:|---:|
| Release | 1 | 1.00× / 1.00× / 1.00× | 78.5% / 90.6% / 89.8% |
| Release | 2 | 2.11× / 1.67× / 1.82× | 76.4% / 89.7% / 89.7% |
| Release | 4 | 3.71× / 2.96× / 3.09× | 74.5% / 88.5% / 88.3% |
| Release | 8 | 6.38× / 6.12× / 6.49× | 65.2% / 78.5% / 78.9% |
| Release | 16 | 6.61× / 6.47× / 6.79× | 49.2% / 64.4% / 64.8% |
| Debug | 1 | 1.00× / 1.00× / 1.00× | 93.6% / 98.1% / 98.0% |
| Debug | 2 | 2.02× / 1.85× / 1.81× | 93.5% / 97.5% / 97.4% |
| Debug | 4 | 3.77× / 3.14× / 3.14× | 92.3% / 97.6% / 97.4% |
| Debug | 8 | 7.16× / 7.25× / 7.39× | 87.2% / 94.7% / 95.5% |
| Debug | 16 | 8.17× / 11.12× / 9.20× | 60.4% / 85.9% / 72.5% |

![Release default-suite core and worker utilization](release-utilization.png)

![Debug default-suite core and worker utilization](debug-utilization.png)

[Physical CPU selection, binary identities and arm order](plan.json) · [Port design and patches](../stock-ports/README.md)

[Direct comparison of each runner’s one-core workload with its 2/4/8/16-core runs](scaling-workload.md)
