# Corrected Windows CI selections against stock

**Keep stock as the production gate.** The detailed findings below identify the case, product, process or previous-stock comparisons that need review before promotion.

The independent candidate timed here also uses 16 as its deferred file-retry threshold in Debug. Stock allows up to 100. Case parity on a particular CI selection cannot validate the intermediate range. The stock integration uses the same native constant for both paths and exercises the boundary with 17 deliberately failing files. [Stock-port design and controls](../stock-ports/README.md)

Each pair ran once on the same physical cores with the same compiler, native unit DLLs, filters and retry settings. The GPU row includes a separate invocation of the required T4-only selection. The local GPU was an RTX 4090. Runtime sums both invocations, and memory is the larger peak. Stock is the reference for case histories and outputs.

| Selection | Servers / cores | Stock s | Prototype s | Time reduction | Stock / prototype cores used | Stock / prototype peak tree GiB |
|---|---:|---:|---:|---:|---:|---:|
| Release CPU | 4 / 4 | 281.32 | 197.98 | 29.6% | 2.51 / 3.51 | 8.89 / 7.68 |
| Release CPU | 8 / 4 | 236.24 | 203.97 | 13.7% | 3.15 / 3.56 | 12.21 / 11.33 |
| Debug CPU | 4 / 4 | 920.42 | 859.14 | Different retry workload | 3.30 / 3.85 | 8.52 / 8.28 |
| Debug CPU | 8 / 4 | 903.35 | 894.30 | Different retry workload | 3.65 / 3.89 | 12.18 / 12.01 |
| Release GPU selection | 8 / 8 | 214.04 | 201.29 | 6.0% | 4.28 / 4.80 | 33.67 / 38.94 |

## Correctness, products and cleanup

Replay counts cover the final suite fixture. Each matching session includes every normalized member and its multiplicity. For the two-part GPU job this inventory is shared. The program column counts unexplained differences after the PE output audit. Every case history includes attempts, final verdict and final-report count. The grace column counts surviving process-tree members before the harness cleans up.

| Selection | Servers | Prototype cases | Failed | Stock / prototype exit | Matched / stock / prototype recordings | Different products | Stock / prototype survivors at grace |
|---|---:|---:|---:|---:|---:|---:|---:|
| Release CPU | 4 | 11,697 | 40 | 1 / 1 | 142 / 142 / 142 | 0 | 1 / 0 |
| Release CPU | 8 | 11,697 | 40 | 1 / 1 | 142 / 142 / 142 | 0 | 2 / 0 |
| Debug CPU | 4 | 11,684 | 40 | 1 / 1 | 142 / 142 / 142 | 0 | 1 / 0 |
| Debug CPU | 8 | 11,684 | 40 | 1 / 1 | 142 / 142 / 142 | 0 | 1 / 0 |
| Release GPU selection | 8 | 18,034 | 23 | 1 / 1 | 0 / 0 / 0 | 0 | 0 / 0 |
| Release GPU selection, required follow-up | 8 | 1 | 0 | 0 / 0 | 0 / 0 / 0 | 0 | 0 / 0 |

## Comparison to the previous stock SDK

- debug-nogpu-4c-4s-stock/primary had 0 changed case histories.
- debug-nogpu-4c-8s-stock/primary had 0 changed case histories.
- release-nogpu-4c-4s-stock/primary had 0 changed case histories.
- release-nogpu-4c-8s-stock/primary had 0 changed case histories.
- release-t4-8c-8s-stock/primary had 0 changed case histories.
- release-t4-8c-8s-stock/t4-only had 0 changed case histories.

[Every changed case against historical stock](previous-stock-differences.json)

## Findings from the same-cap pairs

- debug-nogpu-4c-4s-prototype/primary stock entered the deferred file retry loop for 40 failures. The independent candidate deferred 40 files, exceeded its fixed threshold of 16, and dispatched zero second-attempt file RPCs. The wall times cover different work.
- debug-nogpu-4c-8s-prototype/primary stock entered the deferred file retry loop for 40 failures. The independent candidate deferred 40 files, exceeded its fixed threshold of 16, and dispatched zero second-attempt file RPCs. The wall times cover different work.
- debug-nogpu-4c-8s-prototype/primary case history differences: {'first': 1, 'reports': 1}.

[Pair comparisons, schedule audits and supervisor signals](local-results.json) · [Measured intervals](local-intervals.json) · [Per-case differences](case-differences.jsonl.gz)

## Utilization

[Worker occupancy, in-flight RPCs, CPU and runtime bounds](corrected-scheduling/README.md)

![Stock and prototype CPU use in the Release CPU selection](release-cpu-utilization.png)

![Stock and prototype CPU use in the Debug CPU selection](debug-cpu-utilization.png)
