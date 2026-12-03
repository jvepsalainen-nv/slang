# Incremental patch timings on the full generated suite

Two Windows Release repetitions used eight physical performance cores and eight test servers. The second repetition reversed the run order. Each elapsed change subtracts the preceding configuration's wall time in the same repetition. A negative value means the suite finished earlier.

| Change from preceding configuration | R1 elapsed change s | R2 elapsed change s | Different case histories R1 / R2 | Cases with different observed fault counts R1 / R2 |
|---|---:|---:|---:|---:|
| Rebuilt control and native worker | -0.95 | +0.48 | 0 / 1 | 0 / 0 |
| Adaptive buffer | -1.77 | -0.04 | 0 / 0 | 0 / 0 |
| Blocking worker input | -7.75 | -11.99 | 0 / 0 | 0 / 0 |
| Supervision, bounded reads and compatible scheduler | -10.30 | -9.08 | 0 / 0 | 0 / 0 |
| History order and resource mixing | -1.89 | -4.84 | 0 / 0 | 0 / 0 |

## Absolute timings and native faults

Stock, control, buffer and blocking use the stock coordinator's console diagnostics. Compatible and scheduled use the supervisor event ledger. The two sources can report a worker loss at different levels of detail. Only compatible and scheduled record every native request, attempt and replay.

| Configuration | R1 / R2 elapsed s | Mean cores R1 / R2 | Peak tree GiB R1 / R2 | Observed RPC diagnostics or worker faults R1 / R2 |
|---|---:|---:|---:|---:|
| stock | 82.13 / 82.35 | 4.52 / 4.63 | 13.25 / 14.08 | 4 / 4 |
| control | 81.17 / 82.82 | 4.58 / 4.60 | 13.60 / 15.26 | 4 / 4 |
| buffer | 79.41 / 82.78 | 4.54 / 4.31 | 14.22 / 13.02 | 4 / 4 |
| blocking | 71.66 / 70.79 | 5.13 / 5.22 | 13.72 / 14.51 | 4 / 4 |
| compatible | 61.36 / 61.72 | 6.01 / 6.03 | 14.37 / 14.94 | 4 / 4 |
| scheduled | 59.48 / 56.87 | 5.91 / 6.20 | 12.22 / 12.46 | 4 / 4 |

## Workload differences

stock → control in R2. 135 normalized recordings matched out of 143 and 142, respectively. The reports for `slang-unit-test-tool/replayContextLoadLatestReplay.internal` were `pending-failure, pass` and `pass`.


Compatible and history order differed in per-case native request sequences for 0 cases in R1 and 0 in R2. Each sequence includes the native method, attempt and transport replay. The execution-time observations include any failed requests and recovery. The aggregate worker-fault count alone cannot establish equal work.

[Binary identities, per-run measurements, direct case and output comparisons, and measured intervals](generated-patch-steps.json)
