# Windows stock-runner port measurements

All wall times include native file and unit selections and their normal retries. Generated times are medians of two runs in reverse order. The other rows each have one measured pair. CPU means are whole-job CPU seconds divided by elapsed seconds. Memory is the Windows Job Object peak committed memory. Each process tree ran alone on the workstation with one physical performance core per server.

A percentage requires matching reported case histories, exit codes, native executables and recording inventories in every repetition. The fixture audit below covers the remaining retained outputs.

| Selection | Servers / cores | Stock configuration under test | Frozen stock s | Measured s | Observed wall-time reduction | Mean cores | Peak GiB |
|---|---:|---|---:|---:|---:|---:|---:|
| Release generated | 8/8 | Frozen stock | 82.24 | 82.24 | Reference | 4.58 | 13.66 |
| Release generated | 8/8 | Matched build, original buffer | 82.24 | 82.00 | Different case history or exit | 4.59 | 14.43 |
| Release generated | 8/8 | Adaptive buffer | 82.24 | 81.10 | Different case history or exit | 4.43 | 13.62 |
| Release generated | 8/8 | Adaptive buffer + blocking input | 82.24 | 71.23 | Different case history or exit | 5.17 | 14.11 |
| Release generated | 8/8 | Supervised scheduler, compatible order | 82.24 | 61.54 | Different case history or exit | 6.02 | 14.65 |
| Release generated | 8/8 | Supervised scheduler, history order | 82.24 | 58.17 | Different case history or exit | 6.05 | 12.34 |
| Release cpu | 4/4 | Matched build, original buffer | 281.32 | 290.67 | -3.3% | 2.55 | 8.86 |
| Release cpu | 4/4 | Adaptive buffer | 281.32 | 290.14 | -3.1% | 2.43 | 8.90 |
| Release cpu | 4/4 | Adaptive buffer + blocking input | 281.32 | 249.92 | 11.2% | 2.78 | 8.70 |
| Release cpu | 4/4 | Supervised scheduler, compatible order | 281.32 | 229.00 | 18.6% | 3.28 | 8.47 |
| Release cpu | 4/4 | Supervised scheduler, history order | 281.32 | 213.82 | Different case history or exit | 3.42 | 7.63 |
| Debug cpu | 4/4 | Adaptive buffer + blocking input | 920.42 | 876.37 | 4.8% | 3.45 | 8.42 |
| Debug cpu | 4/4 | Supervised scheduler, history order | 920.42 | 869.20 | 5.6% | 3.85 | 8.17 |
| Release default | 8/8 | Frozen stock | 445.53 | 445.53 | Reference | 5.23 | 42.06 |
| Release default | 8/8 | Adaptive buffer + blocking input | 445.53 | 432.73 | 2.9% | 5.35 | 42.46 |
| Release default | 8/8 | Supervised scheduler, history order | 445.53 | 365.48 | 18.0% | 6.33 | 35.67 |

## Parity and cleanup

| Arm | Compared cases | Different histories | Different programs | Matching / stock / port sessions | Stock / port exit | Port survivors at grace / after cleanup |
|---|---:|---:|---:|---:|---:|---:|
| release-generated-control-r1 | 6,880 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 1 / 0 |
| release-generated-buffer-r1 | 6,880 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 1 / 0 |
| release-generated-blocking-r1 | 6,880 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 2 / 0 |
| release-generated-compatible-r1 | 6,880 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 0 / 0 |
| release-generated-scheduled-r1 | 6,880 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 0 / 0 |
| release-generated-control-r2 | 6,880 | 1 | 0 | 135 / 143 / 142 | 1 / 1 | 1 / 0 |
| release-generated-buffer-r2 | 6,880 | 1 | 0 | 135 / 143 / 142 | 1 / 1 | 2 / 0 |
| release-generated-blocking-r2 | 6,880 | 1 | 0 | 135 / 143 / 142 | 1 / 1 | 2 / 0 |
| release-generated-compatible-r2 | 6,880 | 1 | 0 | 135 / 143 / 142 | 1 / 1 | 0 / 0 |
| release-generated-scheduled-r2 | 6,880 | 1 | 0 | 135 / 143 / 142 | 1 / 1 | 0 / 0 |
| release-cpu-control-r1 | 11,697 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 2 / 0 |
| release-cpu-buffer-r1 | 11,697 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 1 / 0 |
| release-cpu-blocking-r1 | 11,697 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 1 / 0 |
| release-cpu-compatible-r1 | 11,697 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 0 / 0 |
| release-cpu-scheduled-r1 | 11,697 | 1 | 0 | 142 / 142 / 142 | 1 / 1 | 0 / 0 |
| debug-cpu-blocking-r1 | 11,684 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 2 / 0 |
| debug-cpu-scheduled-r1 | 11,684 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 0 / 0 |
| release-default-blocking-r1 | 21,892 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 2 / 0 |
| release-default-scheduled-r1 | 21,892 | 0 | 0 | 142 / 142 / 142 | 1 / 1 | 0 / 0 |

[All measurements, supervisor events and comparisons](results.json) · [Every differing case history](case-differences.jsonl.gz) · [Measured intervals](intervals.json)

## Retained fixture outputs

Every staged fixture was compared with the tracked inputs from its source revision. The audit covers created, modified and missing files across the suite. Automatically named recordings are matched separately by their complete payloads. Residual classifications retain differences in numeric shader output and shared writer order for review.

[Comparison by arm and path](fixture-comparisons.json) · [Raw fixture change inventories and native metadata checks](fixture-outputs.zip)
