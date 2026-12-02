# Retained outputs across complete fixtures

The audit scanned 56 staged fixtures at revision `783706505ad5635cde24d2f59e6f393bc52d4e95`. The table lists one row per comparison. The staged baseline contained 14,069 files after excluding the external dependency junction. Each run ledger records paths created, modified or removed relative to that baseline. A path present in both ledgers is identical when its change type and retained bytes match. Files unchanged in both fixtures contribute zero to these counts.

The final column counts differences outside the selected test tree, including replay recordings created by native units. The generated suite selects `docs/generated/tests/` and the other suites select `tests/`. Paths containing a timestamp or a fixture-specific name can appear in only one run. Each row links to both underlying file ledgers.

| Compared run | Reference | Identical changes | Different at same path | Changed only in reference | Changed only in compared run | Differences outside test tree |
|---|---|---:|---:|---:|---:|---:|
| [compiler-8-control-prototype](compiler-8-control-prototype.jsonl.gz) | [compiler-8-control-stock](compiler-8-control-stock.jsonl.gz) | 168 | 29 | 0 | 0 | 0 |
| [compiler-8-control-rust](compiler-8-control-rust.jsonl.gz) | [compiler-8-control-stock](compiler-8-control-stock.jsonl.gz) | 85 | 112 | 0 | 2 | 0 |
| [compiler-8-overhead1-off-prototype](compiler-8-overhead1-off-prototype.jsonl.gz) | [compiler-8-overhead1-off-stock](compiler-8-overhead1-off-stock.jsonl.gz) | 169 | 28 | 0 | 0 | 0 |
| [compiler-8-overhead1-on-prototype](compiler-8-overhead1-on-prototype.jsonl.gz) | [compiler-8-overhead1-on-stock](compiler-8-overhead1-on-stock.jsonl.gz) | 169 | 28 | 0 | 0 | 0 |
| [compiler-8-overhead2-off-prototype](compiler-8-overhead2-off-prototype.jsonl.gz) | [compiler-8-overhead2-off-stock](compiler-8-overhead2-off-stock.jsonl.gz) | 169 | 28 | 0 | 0 | 0 |
| [compiler-8-overhead2-on-prototype](compiler-8-overhead2-on-prototype.jsonl.gz) | [compiler-8-overhead2-on-stock](compiler-8-overhead2-on-stock.jsonl.gz) | 169 | 28 | 0 | 0 | 0 |
| [compiler-8-overhead3-off-prototype](compiler-8-overhead3-off-prototype.jsonl.gz) | [compiler-8-overhead3-off-stock](compiler-8-overhead3-off-stock.jsonl.gz) | 168 | 29 | 0 | 0 | 0 |
| [compiler-8-overhead3-on-prototype](compiler-8-overhead3-on-prototype.jsonl.gz) | [compiler-8-overhead3-on-stock](compiler-8-overhead3-on-stock.jsonl.gz) | 168 | 29 | 0 | 0 | 0 |
| [default-16-r1-prototype](default-16-r1-prototype.jsonl.gz) | [default-16-r1-stock](default-16-r1-stock.jsonl.gz) | 13,808 | 65 | 265 | 189 | 454 |
| [default-4-r1-prototype](default-4-r1-prototype.jsonl.gz) | [default-4-r1-stock](default-4-r1-stock.jsonl.gz) | 13,807 | 66 | 279 | 249 | 528 |
| [default-8-cold-prototype](default-8-cold-prototype.jsonl.gz) | [default-8-cold-stock](default-8-cold-stock.jsonl.gz) | 13,808 | 65 | 255 | 201 | 456 |
| [default-8-compatible-prototype](default-8-compatible-prototype.jsonl.gz) | [default-8-r1-stock](default-8-r1-stock.jsonl.gz) | 13,809 | 64 | 239 | 275 | 514 |
| [default-8-r1-prototype](default-8-r1-prototype.jsonl.gz) | [default-8-r1-stock](default-8-r1-stock.jsonl.gz) | 13,807 | 66 | 239 | 201 | 440 |
| [default-8-r2-prototype](default-8-r2-prototype.jsonl.gz) | [default-8-r2-stock](default-8-r2-stock.jsonl.gz) | 13,807 | 66 | 253 | 207 | 460 |
| [default-8-r2-stock](default-8-r2-stock.jsonl.gz) | [default-8-r1-stock](default-8-r1-stock.jsonl.gz) | 13,819 | 54 | 239 | 253 | 492 |
| [default-8-r3-prototype](default-8-r3-prototype.jsonl.gz) | [default-8-r3-stock](default-8-r3-stock.jsonl.gz) | 13,806 | 67 | 262 | 207 | 468 |
| [default-8-r3-stock](default-8-r3-stock.jsonl.gz) | [default-8-r1-stock](default-8-r1-stock.jsonl.gz) | 13,817 | 56 | 239 | 262 | 500 |
| [default-8-r4-prototype](default-8-r4-prototype.jsonl.gz) | [default-8-r4-stock](default-8-r4-stock.jsonl.gz) | 13,808 | 65 | 253 | 207 | 460 |
| [default-8-r4-stock](default-8-r4-stock.jsonl.gz) | [default-8-r1-stock](default-8-r1-stock.jsonl.gz) | 13,819 | 54 | 239 | 253 | 492 |
| [default-8-r5-prototype](default-8-r5-prototype.jsonl.gz) | [default-8-r5-stock](default-8-r5-stock.jsonl.gz) | 13,807 | 66 | 243 | 205 | 448 |
| [default-8-r5-stock](default-8-r5-stock.jsonl.gz) | [default-8-r1-stock](default-8-r1-stock.jsonl.gz) | 13,819 | 54 | 239 | 243 | 482 |
| [default-8-reference-rust](default-8-reference-rust.jsonl.gz) | [default-8-r1-stock](default-8-r1-stock.jsonl.gz) | 12,823 | 315 | 974 | 267 | 495 |
| [default-8-resources-prototype](default-8-resources-prototype.jsonl.gz) | [default-8-r1-stock](default-8-r1-stock.jsonl.gz) | 13,810 | 63 | 239 | 285 | 524 |
| [generated-16-r1-prototype](generated-16-r1-prototype.jsonl.gz) | [generated-16-r1-stock](generated-16-r1-stock.jsonl.gz) | 556 | 2 | 255 | 193 | 448 |
| [generated-4-r1-prototype](generated-4-r1-prototype.jsonl.gz) | [generated-4-r1-stock](generated-4-r1-stock.jsonl.gz) | 556 | 2 | 231 | 227 | 458 |
| [generated-8-cold-prototype](generated-8-cold-prototype.jsonl.gz) | [generated-8-cold-stock](generated-8-cold-stock.jsonl.gz) | 556 | 2 | 213 | 183 | 396 |
| [generated-8-compatible-prototype](generated-8-compatible-prototype.jsonl.gz) | [generated-8-r1-stock](generated-8-r1-stock.jsonl.gz) | 556 | 2 | 195 | 271 | 466 |
| [generated-8-r1-prototype](generated-8-r1-prototype.jsonl.gz) | [generated-8-r1-stock](generated-8-r1-stock.jsonl.gz) | 556 | 2 | 195 | 179 | 374 |
| [generated-8-r2-prototype](generated-8-r2-prototype.jsonl.gz) | [generated-8-r2-stock](generated-8-r2-stock.jsonl.gz) | 556 | 2 | 224 | 185 | 409 |
| [generated-8-r2-stock](generated-8-r2-stock.jsonl.gz) | [generated-8-r1-stock](generated-8-r1-stock.jsonl.gz) | 556 | 2 | 195 | 224 | 419 |
| [generated-8-r3-prototype](generated-8-r3-prototype.jsonl.gz) | [generated-8-r3-stock](generated-8-r3-stock.jsonl.gz) | 556 | 2 | 205 | 191 | 396 |
| [generated-8-r3-stock](generated-8-r3-stock.jsonl.gz) | [generated-8-r1-stock](generated-8-r1-stock.jsonl.gz) | 556 | 2 | 195 | 205 | 400 |
| [generated-8-r4-prototype](generated-8-r4-prototype.jsonl.gz) | [generated-8-r4-stock](generated-8-r4-stock.jsonl.gz) | 556 | 2 | 219 | 181 | 400 |
| [generated-8-r4-stock](generated-8-r4-stock.jsonl.gz) | [generated-8-r1-stock](generated-8-r1-stock.jsonl.gz) | 556 | 2 | 195 | 219 | 414 |
| [generated-8-r5-prototype](generated-8-r5-prototype.jsonl.gz) | [generated-8-r5-stock](generated-8-r5-stock.jsonl.gz) | 556 | 2 | 229 | 197 | 426 |
| [generated-8-r5-stock](generated-8-r5-stock.jsonl.gz) | [generated-8-r1-stock](generated-8-r1-stock.jsonl.gz) | 556 | 2 | 195 | 229 | 424 |
| [generated-8-reference-rust](generated-8-reference-rust.jsonl.gz) | [generated-8-r1-stock](generated-8-r1-stock.jsonl.gz) | 305 | 251 | 197 | 255 | 448 |
| [generated-8-resources-prototype](generated-8-resources-prototype.jsonl.gz) | [generated-8-r1-stock](generated-8-r1-stock.jsonl.gz) | 556 | 2 | 195 | 265 | 460 |
| [mixed-8-control-prototype](mixed-8-control-prototype.jsonl.gz) | [mixed-8-control-stock](mixed-8-control-stock.jsonl.gz) | 168 | 0 | 0 | 0 | 0 |
| [mixed-8-control-rust](mixed-8-control-rust.jsonl.gz) | [mixed-8-control-stock](mixed-8-control-stock.jsonl.gz) | 168 | 0 | 0 | 0 | 0 |

## Comparing replay sessions across timestamps

Two sessions match when every relative member name, change type, blob ID and recorded length agrees after removing the timestamp directory. Duplicate sessions count separately. Identical bytes establish that two runs retained the same recording. Checking a recording for correctness also requires validating its calls and indices. The table shows the preselected eight-worker pairs for the default and generated suites. The JSON summary contains every comparison.

| Suite | Replay directory | Stock sessions | C++ prototype sessions | Matched byte-for-byte |
|---|---|---:|---:|---:|
| default | `.slang-replays` | 107 | 88 | 58 |
| default | `.slang-replays-fs-test` | 1 | 1 | 1 |
| default | `.slang-replays-test` | 4 | 4 | 4 |
| generated | `.slang-replays` | 85 | 77 | 36 |
| generated | `.slang-replays-fs-test` | 1 | 1 | 1 |
| generated | `.slang-replays-test` | 4 | 4 | 4 |

[Pair counts and session comparisons](summary.json) · [Per-path differences](differences.jsonl.gz)
