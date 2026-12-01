# Retained files from the first eight-core generated-suite pair

Stock and the scored prototype reported the same 6,880 final verdicts. In the generated test tree, 556 changed files matched byte for byte. Of the other two, one matched after path and line-ending normalization and one was a 9,683-byte SPIR-V module with different bytes. Outside the test tree, all 195 stock-only paths and 179 prototype-only paths belonged to native replay directories. The manifests include every retained change in the staged fixture, excluding its shared external-dependency junction. [Stock manifest](generated-8-r1-stock.jsonl.gz) · [Prototype manifest](generated-8-r1-prototype.jsonl.gz)

The native recorder ordinarily names each session using local time to the millisecond. We compared sessions within each root after removing only that timestamp. A match requires the same relative member paths, file sizes and Git blob IDs across the entire session. Each matching session is consumed once, so duplicate recordings still count separately. [Native naming and file creation](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/source/slang-record-replay/replay-context.cpp#L393-L478) · [Comparison code](../../../fixture_outputs.py)

| Replay root | Stock sessions | Prototype sessions | Byte-identical pairs | Unmatched stock | Unmatched prototype |
|---|---:|---:|---:|---:|---:|
| `.slang-replays-test` | 4 | 4 | 4 | 0 | 0 |
| `.slang-replays-fs-test` | 1 | 1 | 1 | 0 | 0 |
| `.slang-replays` | 85 | 77 | 36 | 49 | 41 |

Timestamp differences account for all five sessions in the two dedicated test roots. The default replay root differs in both the number of sessions and their contents. Millisecond timestamp names contain no worker or process ID, and the recorder opens mirror files for shared writing. Those properties allow two recording starts to select the same path. The full-suite logs do not establish which process wrote each mirror file. The unmatched sessions remain an open output difference. [Comparison counts and manifest digests](summary.json) · [Mirror file access mode](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/source/slang-record-replay/replay-stream.cpp#L131-L148)
