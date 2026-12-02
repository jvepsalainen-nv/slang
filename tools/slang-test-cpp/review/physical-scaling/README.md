# One-core and sixteen-core scaling controls

Each pair ran once on the same physical allocation with one native server per allocated core. Both CPU allocation and worker count change between the one-core and sixteen-core measurements. The separate four-, eight- and sixteen-server comparisons hold the allocation at eight performance cores. [Machine-readable results](progress.json) · [Run archives](index.json)

| Suite | Physical cores | Runner | Parent s | Mean cores | Allocation used | Seconds at ≥95% | Peak tree GiB |
|---|---:|---|---:|---:|---:|---:|---:|
| mixed | 16 | stock | 11.86 | 3.72 | 23.2% | 0.0 | 28.86 |
| mixed | 16 | prototype | 8.05 | 5.51 | 34.4% | 0.0 | 29.91 |
| mixed | 1 | stock | 26.98 | 0.76 | 76.1% | 0.0 | 3.63 |
| mixed | 1 | prototype | 23.03 | 0.88 | 88.1% | 0.0 | 3.68 |
| compiler | 16 | stock | 20.07 | 5.73 | 35.8% | 0.0 | 7.53 |
| compiler | 16 | prototype | 25.65 | 4.62 | 28.9% | 0.0 | 7.54 |
| compiler | 1 | stock | 242.16 | 0.31 | 30.9% | 5.0 | 1.49 |
| compiler | 1 | prototype | 139.27 | 0.51 | 50.9% | 0.0 | 1.50 |
| generated | 16 | stock | 56.07 | 8.43 | 52.7% | 0.0 | 24.39 |
| generated | 16 | prototype | 57.50 | 8.32 | 52.0% | 0.0 | 19.51 |
| generated | 1 | stock | 512.05 | 0.59 | 58.9% | 55.0 | 2.99 |
| generated | 1 | prototype | 386.44 | 0.77 | 76.9% | 70.0 | 2.84 |
| default | 16 | stock | 383.26 | 7.92 | 49.5% | 0.0 | 66.43 |
| default | 16 | prototype | 306.05 | 10.01 | 62.6% | 25.0 | 53.48 |
| default | 1 | stock | 2519.98 | 0.77 | 77.3% | 575.0 | 12.65 |
| default | 1 | prototype | 2148.41 | 0.90 | 89.8% | 755.0 | 12.20 |

## Physical allocation

- 1 physical core used class 1 on logical CPU 0.
- 16 physical cores used class 0 on logical CPUs 2, 3, 4, 5, 6, 7, 8, 9 and class 1 on logical CPUs 0, 1, 10, 11, 12, 13, 22, 23.

The mean divides Windows Job Object CPU time by parent wall time. Time at 95% uses five-second samples and the allocation of that row. Peak memory is job-wide commit.

## Correctness and cleanup

Paired entries list stock first and prototype second. A survivor is a descendant still alive after the supervisor's grace period. The last process count is taken after external cleanup. Difference counts include missing cases, changed first or final verdicts, changed sequences of reported attempts, and final report counts other than one. A case can have multiple differences. [Per-pair counts](console-signals.json) · [Per-case differences](console-differences.jsonl.gz)

| Suite | Cores | Case IDs | Exit codes | Survivors at grace | Remaining after cleanup | Missing or repeated finals | Difference counts |
|---|---:|---|---|---|---|---|---|
| mixed | 16 | 168 / 168 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | none |
| mixed | 1 | 168 / 168 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | none |
| compiler | 16 | 6133 / 6133 | 1 / 1 | 0 / 0 | 0 / 0 | 0 / 0 | none |
| compiler | 1 | 6133 / 6133 | 1 / 1 | 0 / 0 | 0 / 0 | 0 / 0 | none |
| generated | 16 | 6880 / 6880 | 1 / 1 | 1 / 0 | 0 / 0 | 0 / 0 | none |
| generated | 1 | 6880 / 6880 | 1 / 1 | 1 / 0 | 0 / 0 | 0 / 0 | none |
| default | 16 | 21892 / 21892 | 1 / 1 | 1 / 0 | 0 / 0 | 0 / 0 | cases 1, final 1, first 1, reports 1 |
| default | 1 | 21892 / 21892 | 1 / 1 | 2 / 0 | 0 / 0 | 0 / 0 | none |
