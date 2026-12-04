# Workload differences from one core and one test server

Each row compares a runner with its own one-core run in the same build. The elapsed ratio divides the one-core wall time by the listed run’s wall time. Different case histories include selection, first attempts, retries and final verdicts. For the two scheduled runners the trace also exposes every native method, attempt and transport replay per case. Stock records console diagnostics and case histories. Its native method counts are unavailable.

| Build | Runner | Cores and servers | Elapsed ratio | Different case histories | Different native sequences | Different executables | Matched / one-core / listed recordings | RPC diagnostics or faults, one-core / listed |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Release | Stock | 2 | 2.11× | 0 | Unavailable | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Stock | 4 | 3.71× | 0 | Unavailable | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Stock | 8 | 6.38× | 0 | Unavailable | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Stock | 16 | 6.61× | 1 | Unavailable | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Independent prototype | 2 | 1.67× | 0 | 0 | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Independent prototype | 4 | 2.96× | 0 | 0 | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Independent prototype | 8 | 6.12× | 0 | 0 | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Independent prototype | 16 | 6.47× | 0 | 0 | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Ported stock | 2 | 1.82× | 0 | 0 | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Ported stock | 4 | 3.09× | 1 | 1 | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Ported stock | 8 | 6.49× | 0 | 0 | 0 | 142 / 142 / 142 | 0 / 0 |
| Release | Ported stock | 16 | 6.79× | 0 | 0 | 0 | 142 / 142 / 142 | 0 / 0 |
| Debug | Stock | 2 | 2.02× | 0 | Unavailable | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Stock | 4 | 3.77× | 0 | Unavailable | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Stock | 8 | 7.16× | 0 | Unavailable | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Stock | 16 | 8.17× | 7 | Unavailable | 0 | 142 / 142 / 142 | 7 / 14 |
| Debug | Independent prototype | 2 | 1.85× | 0 | 0 | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Independent prototype | 4 | 3.14× | 0 | 0 | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Independent prototype | 8 | 7.25× | 0 | 0 | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Independent prototype | 16 | 11.12× | 7 | 0 | 0 | 142 / 142 / 142 | 7 / 14 |
| Debug | Ported stock | 2 | 1.81× | 0 | 0 | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Ported stock | 4 | 3.14× | 1 | 1 | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Ported stock | 8 | 7.39× | 0 | 0 | 0 | 142 / 142 / 142 | 7 / 7 |
| Debug | Ported stock | 16 | 9.20× | 7 | 0 | 0 | 142 / 142 / 142 | 7 / 14 |

An elapsed ratio that spans different histories, outputs or transport faults includes the time spent on those differences. Stock diagnostic counts are console occurrences. The scheduled runners report supervisor events. The sixteen-core allocation includes eight efficiency cores. [Cases, native sequences, exit codes and exact timings](scaling-workload.json) · [Per-run outputs, CPU, memory and cleanup](measurements.md)
