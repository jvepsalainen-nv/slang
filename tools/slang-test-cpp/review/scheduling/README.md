# Scheduling on eight physical cores

Each row uses eight persistent native workers and eight device permits. Seconds saved is compatible-order wall time minus the listed policy's wall time for the same suite. Each policy has one measured invocation. The reference for test outcomes is the first stock run of that suite. A difference includes a missing ID, a changed sequence of reported attempts and verdicts, or any final report count other than one. Eligible idle slot-seconds counts free slots up to the number of individually eligible queued groups at each instant. Two such groups can still compete for the same path or the last device permit, so this is an upper bound on idle slot time the scheduler could recover.

| Suite | Policy | Wall s | Seconds saved from compatible order | First dispatch s | Four slots in RPC s | First native reply s | First disposition s | File discovery done s | Eligible idle slot-seconds | Seconds with CPU work queued and all slots assigned | Differing cases |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| default | [compatible](default-8-compatible-prototype.zip) | 386.90 | 0.00 | 1.56 | 1.56 | 1.78 | 1.79 | 356.19 | 0.116 | 335.95 | 1 |
| default | [resources](default-8-resources-prototype.zip) | 387.33 | -0.42 | 1.62 | 1.62 | 1.85 | 1.86 | 355.95 | 0.112 | 333.75 | 1 |
| default | [history](default-8-r1-prototype.zip) | 359.07 | 27.83 | 1.57 | 1.57 | 26.75 | 26.75 | 334.06 | 0.138 | 307.13 | 1 |
| generated | [compatible](generated-8-compatible-prototype.zip) | 68.03 | 0.00 | 0.29 | 0.30 | 0.47 | 0.47 | 40.45 | 0.088 | 48.24 | 0 |
| generated | [resources](generated-8-resources-prototype.zip) | 68.59 | -0.56 | 0.30 | 0.31 | 0.49 | 0.49 | 41.40 | 0.088 | 43.98 | 0 |
| generated | [history](generated-8-r1-prototype.zip) | 72.95 | -4.92 | 1.56 | 1.56 | 1.79 | 1.79 | 49.99 | 0.109 | 43.12 | 1 |

## File-phase scheduling headroom

The model holds measured file-group service times fixed. The resource lower bound accounts for slots, device permits, the longest group, and serialized output ownership. The feasible replay uses longest-ready-first ordering with the recorded release timestamps. Those release times depend on the measured run's bounded queue. Making all groups available at the start estimates the effect of earlier discovery under the same service costs. Changes in native contention can change those costs in a real run.

The measured-release lower bound also includes the earliest possible completion of each group given its release time. Its gap to the observed time bounds the saving possible through reordering at those release times.

| Suite | Policy | Observed s | Resource lower bound s | Measured-release lower bound s | Maximum saving with measured releases s | Feasible with measured releases s | Feasible with all groups ready s |
|---|---|---:|---:|---:|---:|---:|---:|
| default | compatible | 356.87 | 335.27 | 356.52 | 0.348336 | 356.52 | 335.27 |
| default | resources | 357.26 | 335.49 | 357.00 | 0.260212 | 357.00 | 335.49 |
| default | history | 332.55 | 320.11 | 332.55 | 0.000026 | 332.55 | 320.11 |
| generated | compatible | 40.19 | 35.22 | 40.19 | 0.000032 | 40.19 | 35.22 |
| generated | resources | 41.12 | 34.77 | 41.12 | 0.000010 | 41.12 | 34.77 |
| generated | history | 49.65 | 36.35 | 49.65 | 0.000016 | 49.65 | 36.35 |

## File-phase drain

The last enqueue is the last initial file group released by discovery. The last admission is the point at which every initial file group has an assigned worker. Both drain intervals end when the last initial file group finishes. The final column measures the rest of the run, including native units, deferred retries and shutdown.

| Suite | Policy | Last enqueue to file completion s | Last admission to file completion s | File completion to parent exit s |
|---|---|---:|---:|---:|
| default | compatible | 0.958 | 0.516 | 29.754 |
| default | resources | 1.596 | 1.075 | 29.781 |
| default | history | 0.000 | 0.000 | 26.222 |
| generated | compatible | 0.017 | 0.017 | 27.562 |
| generated | resources | 0.010 | 0.010 | 27.177 |
| generated | history | 0.004 | 0.004 | 23.015 |

## Fixed pre-neural workload

The cohort contains default-suite test paths that sort before `tests/neural/`. Each policy's manifest is compared with the cases reported by stock. The digest covers sorted case IDs, including directive and backend suffixes. Elapsed times run from process launch to the last initial group and the last group including retries.

| Policy | Stock IDs | Policy IDs | Identical ID digest | Changed first | Changed final | Initial groups done s | Including retries s |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| compatible | 17879 | 17879 | yes | 0 | 0 | 234.01 | 234.01 |
| resources | 17879 | 17879 | yes | 0 | 0 | 234.36 | 234.36 |
| history | 17879 | 17879 | yes | 0 | 0 | 332.85 | 332.85 |

## Reproducing the comparison

Each row's policy links to its queue, phase and fixed-cohort analysis. The matching run archive contains the coordinator event stream and process-tree samples. [Reproduction commands](../../README.md) · [Analysis archive hashes](index.json) · [Per-case differences](policy-differences.jsonl.gz) · [All policy metrics](policies.json)
