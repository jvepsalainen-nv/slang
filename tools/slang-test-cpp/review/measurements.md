# Paired workstation results

Elapsed time is measured to coordinator exit. Peak memory is Windows Job Object peak commit across the complete tree. The time to a verified empty tree includes the supervisor’s grace period when a descendant survives. Every primary arm used eight workers, affinity mask 0xc03c03 and normal Release retries.

| Suite | Pair | Stock seconds | Prototype seconds | Time ratio | Stock GiB | Prototype GiB | Memory ratio | Differing IDs | Changed first | Changed final |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| default | 1 | 424.40 | 359.07 | 0.8461 | 42.09 | 36.17 | 0.8594 | 1 | 1 | 0 |
| default | 2 | 423.94 | 358.68 | 0.8461 | 42.26 | 35.81 | 0.8475 | 0 | 0 | 0 |
| default | 3 | 424.44 | 368.21 | 0.8675 | 42.73 | 38.18 | 0.8936 | 1 | 1 | 1 |
| default | 4 | 420.11 | 360.38 | 0.8578 | 41.70 | 37.57 | 0.9010 | 0 | 0 | 0 |
| default | 5 | 421.89 | 359.84 | 0.8529 | 41.90 | 34.00 | 0.8114 | 1 | 1 | 0 |
| generated | 1 | 78.92 | 72.95 | 0.9244 | 13.67 | 13.59 | 0.9946 | 1 | 1 | 0 |
| generated | 2 | 79.73 | 67.59 | 0.8478 | 13.45 | 12.55 | 0.9328 | 0 | 0 | 0 |
| generated | 3 | 79.02 | 70.01 | 0.8860 | 13.42 | 13.00 | 0.9689 | 0 | 0 | 0 |
| generated | 4 | 79.33 | 67.79 | 0.8545 | 13.57 | 13.05 | 0.9620 | 0 | 0 | 0 |
| generated | 5 | 79.75 | 72.64 | 0.9109 | 12.65 | 13.46 | 1.0637 | 0 | 0 | 0 |

Differing IDs counts cases with a missing ID, a changed sequence of reported outcomes, or a final report count other than one. The first and final columns count changed verdicts among shared IDs. The ledgers retain the full sequence visible on the native console, including pending-retry reports. [Counts for every C++ comparison](paired-console-signals.json) · [Per-case discrepancies](paired-console-differences.jsonl.gz)

| Suite | Median stock s | Median prototype s | Median paired ratio (range) | Ratio of median times | Worst paired memory ratio |
|---|---:|---:|---:|---:|---:|
| default | 423.94 | 359.84 | 0.8529 (0.8461–0.8675) | 0.8488 | 0.9010 |
| generated | 79.33 | 70.01 | 0.8860 (0.8478–0.9244) | 0.8826 | 1.0637 |

The timing check uses the ratio of the two five-run medians. The memory check applies the growth ceiling to each pair. The last column lists repetitions in which both runners selected the pre-tuning stock inventory, reported the same sequence of case outcomes, and returned the same process exit code. Required outputs, native diagnostics and worker recovery have separate evidence.

| Suite | Median time within limit | Every paired peak within limit | Repetitions with matching console outcomes and exit |
|---|---|---|---|
| default | yes (≤0.90) | yes (≤1.10) | 2, 4 |
| generated | yes (≤1.05) | yes (≤1.10) | 2, 3, 4, 5 |

## Fresh private cache controls

Each runner started once per suite with empty private temporary, CUDA, OpenGL and XDG cache directories. The OS file cache was uncontrolled. The warm columns give the five-run primary medians for context. A single private-cache pair per suite cannot isolate the cost of warming any one cache.

| Suite | Warm stock median s | Warm prototype median s | Private stock s | Private prototype s | Private stock / prototype peak GiB | Private pair differing cases | Private pair changed finals |
|---|---:|---:|---:|---:|---|---:|---:|
| default | 423.94 | 359.84 | 426.84 | 367.22 | 42.56 / 36.51 | 1 | 0 |
| generated | 79.33 | 70.01 | 79.70 | 69.09 | 13.48 / 12.81 | 0 | 0 |

## Fixed pre-neural outcomes across default-suite comparisons

The pre-tuning stock ledger defines these 17,879 case IDs. Their paths start with `tests/` and sort before `tests/neural/`. The columns count reported cases, including skips. Changing execution order preserves membership. Each row uses its paired stock run, except the two supplemental scheduling policies, which use the first eight-worker stock run.

| Prototype arm | Stock IDs present | Prototype IDs present | Differing cases | Changed first | Changed final |
|---|---:|---:|---:|---:|---:|
| default-16-r1-prototype | 17879 | 17879 | 0 | 0 | 0 |
| default-8-r1-prototype | 17879 | 17879 | 0 | 0 | 0 |
| default-4-r1-prototype | 17879 | 17879 | 0 | 0 | 0 |
| default-8-r2-prototype | 17879 | 17879 | 0 | 0 | 0 |
| default-8-r3-prototype | 17879 | 17879 | 1 | 1 | 1 |
| default-8-r4-prototype | 17879 | 17879 | 0 | 0 | 0 |
| default-8-r5-prototype | 17879 | 17879 | 0 | 0 | 0 |
| default-8-cold-prototype | 17879 | 17879 | 0 | 0 | 0 |
| default-8-compatible-prototype | 17879 | 17879 | 0 | 0 | 0 |
| default-8-resources-prototype | 17879 | 17879 | 0 | 0 | 0 |

## Utilization and cleanup across all arms

The mean-core column divides job CPU seconds by parent wall time. Windows reads final job accounting after allowing descendants up to 15 seconds to exit, so it can include CPU consumed after the parent exits. The 7.6-core threshold uses time-weighted five-second means from samples taken while the parent ran. A partial final bin uses its observed width. Fractions use the entire parent wall time. The machine-readable table also records the sampled mean and the interval from the last sample to parent exit. A dash identifies a run with sampling disabled. The Rust rows retain absolute measurements and the outcome differences in their parity ledgers.

| Arm | Parent s | Mean cores | Seconds ≥7.6 | Wall % ≥7.6 | Peak GiB | Tree empty s | Surviving processes before forced cleanup |
|---|---:|---:|---:|---:|---:|---:|---|
| generated-16-r1-prototype | 69.88 | 5.14 | 10.0 | 14.3 | 26.41 | 69.88 | none |
| generated-16-r1-stock | 63.21 | 6.08 | 0.0 | 0.0 | 24.27 | 78.22 | mspdbsrv.exe |
| default-16-r1-stock | 453.31 | 5.87 | 45.0 | 9.9 | 65.41 | 468.32 | mspdbsrv.exe |
| default-16-r1-prototype | 408.31 | 6.45 | 50.0 | 12.2 | 55.12 | 408.31 | none |
| generated-8-r1-prototype | 72.95 | 4.55 | 0.0 | 0.0 | 13.59 | 72.96 | none |
| generated-8-r1-stock | 78.92 | 4.55 | 0.0 | 0.0 | 13.67 | 93.93 | mspdbsrv.exe |
| default-8-r1-stock | 424.40 | 5.22 | 70.0 | 16.5 | 42.09 | 439.42 | mspdbsrv.exe |
| default-8-r1-prototype | 359.07 | 6.09 | 65.0 | 18.1 | 36.17 | 359.07 | none |
| generated-4-r1-stock | 140.37 | 2.69 | 0.0 | 0.0 | 8.36 | 155.39 | mspdbsrv.exe |
| generated-4-r1-prototype | 107.25 | 3.50 | 0.0 | 0.0 | 7.31 | 107.25 | none |
| default-4-r1-prototype | 595.05 | 3.59 | 0.0 | 0.0 | 23.42 | 595.05 | none |
| default-4-r1-stock | 697.16 | 3.06 | 0.0 | 0.0 | 22.80 | 712.18 | mspdbsrv.exe |
| default-8-r2-prototype | 358.68 | 6.08 | 75.0 | 20.9 | 35.81 | 358.68 | none |
| default-8-r2-stock | 423.94 | 5.25 | 80.0 | 18.9 | 42.26 | 438.95 | mspdbsrv.exe |
| generated-8-r2-stock | 79.73 | 4.73 | 0.0 | 0.0 | 13.45 | 94.76 | mspdbsrv.exe, vctip.exe |
| generated-8-r2-prototype | 67.59 | 5.20 | 0.0 | 0.0 | 12.55 | 67.59 | none |
| default-8-r3-stock | 424.44 | 5.25 | 65.0 | 15.3 | 42.73 | 439.46 | vctip.exe, mspdbsrv.exe |
| default-8-r3-prototype | 368.21 | 5.97 | 70.0 | 19.0 | 38.18 | 368.21 | none |
| generated-8-r3-prototype | 70.01 | 5.04 | 5.0 | 7.1 | 13.00 | 70.01 | none |
| generated-8-r3-stock | 79.02 | 4.73 | 0.0 | 0.0 | 13.42 | 94.04 | mspdbsrv.exe |
| default-8-r4-prototype | 360.38 | 6.08 | 70.0 | 19.4 | 37.57 | 360.38 | none |
| default-8-r4-stock | 420.11 | 5.31 | 70.0 | 16.7 | 41.70 | 435.11 | mspdbsrv.exe |
| generated-8-r4-stock | 79.33 | 4.74 | 0.0 | 0.0 | 13.57 | 94.34 | mspdbsrv.exe |
| generated-8-r4-prototype | 67.79 | 5.12 | 0.0 | 0.0 | 13.05 | 67.79 | none |
| default-8-r5-stock | 421.89 | 5.29 | 80.0 | 19.0 | 41.90 | 436.91 | mspdbsrv.exe |
| default-8-r5-prototype | 359.84 | 6.10 | 75.0 | 20.8 | 34.00 | 359.84 | none |
| generated-8-r5-prototype | 72.64 | 4.81 | 0.0 | 0.0 | 13.46 | 72.64 | none |
| generated-8-r5-stock | 79.75 | 4.71 | 0.0 | 0.0 | 12.65 | 94.76 | mspdbsrv.exe |
| default-8-reference-rust | 358.31 | 5.76 | 90.0 | 25.1 | 41.56 | 358.31 | none |
| default-8-cold-stock | 426.84 | 5.31 | 70.0 | 16.4 | 42.56 | 441.85 | mspdbsrv.exe |
| default-8-cold-prototype | 367.22 | 6.08 | 75.0 | 20.4 | 36.51 | 367.22 | none |
| default-8-compatible-prototype | 386.90 | 5.84 | 90.0 | 23.3 | 41.85 | 386.90 | none |
| default-8-resources-prototype | 387.33 | 5.82 | 85.0 | 21.9 | 41.95 | 387.33 | none |
| generated-8-reference-rust | 83.49 | 4.27 | 0.0 | 0.0 | 13.68 | 83.49 | none |
| generated-8-cold-stock | 79.70 | 4.76 | 0.0 | 0.0 | 13.48 | 94.73 | mspdbsrv.exe |
| generated-8-cold-prototype | 69.09 | 5.15 | 0.0 | 0.0 | 12.81 | 69.09 | none |
| generated-8-compatible-prototype | 68.03 | 5.46 | 0.0 | 0.0 | 13.51 | 68.03 | none |
| generated-8-resources-prototype | 68.59 | 5.42 | 0.0 | 0.0 | 14.47 | 68.59 | none |
| compiler-8-control-stock | 33.88 | 3.13 | 0.0 | 0.0 | 4.65 | 33.88 | none |
| compiler-8-control-prototype | 21.47 | 4.89 | 0.0 | 0.0 | 4.59 | 21.47 | none |
| compiler-8-control-rust | 32.60 | 2.85 | 0.0 | 0.0 | 4.21 | 32.60 | none |
| mixed-8-control-stock | 9.55 | 2.82 | 0.0 | 0.0 | 21.86 | 9.55 | none |
| mixed-8-control-prototype | 7.31 | 3.79 | 0.0 | 0.0 | 21.86 | 7.31 | none |
| mixed-8-control-rust | 7.20 | 3.57 | 0.0 | 0.0 | 18.47 | 7.20 | none |
| compiler-8-overhead1-on-stock | 34.04 | 3.15 | 0.0 | 0.0 | 4.53 | 34.04 | none |
| compiler-8-overhead1-on-prototype | 21.26 | 4.81 | 0.0 | 0.0 | 4.52 | 21.26 | none |
| compiler-8-overhead1-off-stock | 33.75 | 3.17 | — | — | 4.60 | 33.75 | none |
| compiler-8-overhead1-off-prototype | 21.43 | 4.72 | — | — | 4.68 | 21.43 | none |
| compiler-8-overhead2-off-stock | 34.03 | 3.14 | — | — | 4.60 | 34.03 | none |
| compiler-8-overhead2-off-prototype | 21.42 | 4.82 | — | — | 4.63 | 21.42 | none |
| compiler-8-overhead2-on-stock | 33.82 | 3.14 | 0.0 | 0.0 | 4.57 | 33.82 | none |
| compiler-8-overhead2-on-prototype | 26.10 | 3.98 | 0.0 | 0.0 | 4.56 | 26.10 | none |
| compiler-8-overhead3-on-stock | 34.32 | 3.15 | 0.0 | 0.0 | 4.61 | 34.32 | none |
| compiler-8-overhead3-on-prototype | 21.30 | 4.84 | 0.0 | 0.0 | 4.67 | 21.30 | none |
| compiler-8-overhead3-off-stock | 33.83 | 3.09 | — | — | 4.58 | 33.83 | none |
| compiler-8-overhead3-off-prototype | 21.41 | 4.79 | — | — | 4.58 | 21.41 | none |

## Rust outcome equivalence

| Suite | Stock IDs | Rust IDs | Issue counts |
|---|---:|---:|---|
| default | 21892 | 21844 | first-verdict 251, missing-rust-manifest 73, missing-rust-final 73, final-verdict 151, missing-native-final 25 |
| generated | 6880 | 6880 | none |
| compiler | 6133 | 6133 | final-verdict 5, first-verdict 5 |
| mixed | 168 | 168 | none |

## Instrumentation control

The compiler-only control disables retries and uses the frozen selection. Each stock comparison toggles external sampling. Each prototype comparison toggles both external sampling and its per-event ledger. Times include process startup.

| Runner | Pair | Sampling off s | Sampling on s | Time ratio | IDs off / on | Differing cases | Exit off / on |
|---|---:|---:|---:|---:|---|---:|---|
| stock | 1 | 33.75 | 34.04 | 1.0084 | 6133 / 6133 | 0 | 1 / 1 |
| stock | 2 | 34.03 | 33.82 | 0.9940 | 6133 / 6133 | 0 | 1 / 1 |
| stock | 3 | 33.83 | 34.32 | 1.0143 | 6133 / 6133 | 0 | 1 / 1 |
| stock | Matched median (n=3) | | | 1.0084 | | | |
| prototype | 1 | 21.43 | 21.26 | 0.9921 | 6133 / 6133 | 0 | 1 / 1 |
| prototype | 2 | 21.42 | 26.10 | 1.2181 | 6133 / 6133 | 0 | 1 / 1 |
| prototype | 3 | 21.41 | 21.30 | 0.9947 | 6133 / 6133 | 0 | 1 / 1 |
| prototype | Matched median (n=3) | | | 0.9947 | | | |

The median includes pairs with identical selected cases, reported attempts, final verdicts and exit codes. In the case ledger, the reference arm has sampling off and the comparison arm has it on. [Per-case instrumentation differences](instrumentation-differences.jsonl.gz)
