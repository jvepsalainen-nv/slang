# Saved Rust candidate on eight physical cores

All three coordinators used eight worker slots. The full-suite C++ times are from the preselected first pair. The compiler and mixed controls use their fixed selections. The elapsed times cover the complete invocation. The saved Rust executable has SHA-256 `c58a9d1582faf320cdce8d8a7b969c38e63fcf2a5929b73c287ae455f22f0f88`.

| Suite | Stock C++ s | C++ prototype s | Saved Rust s | Stock IDs | C++ prototype IDs | Rust IDs | Exit codes, stock / prototype / Rust |
|---|---:|---:|---:|---:|---:|---:|---|
| default | 424.40 | 359.07 | 358.31 | 21892 | 21892 | 21844 | 1 / 1 / 1 |
| generated | 78.92 | 72.95 | 83.49 | 6880 | 6880 | 6880 | 1 / 1 / 1 |
| compiler | 33.88 | 21.47 | 32.60 | 6133 | 6133 | 6133 | 1 / 1 / 1 |
| mixed | 9.55 | 7.31 | 7.20 | 168 | 168 | 168 | 0 / 0 / 0 |

## Outcomes compared with Rust

Missing IDs count cases present only on the opposite side. First and final differences apply to shared IDs and include missing signals. Multiplicity counts shared cases whose Rust manifest or final count, or C++ final count, differed from one.

| Suite | C++ comparison | Missing from C++ | Missing from Rust | Changed first | Changed final | Multiplicity |
|---|---|---:|---:|---:|---:|---:|
| default | stock | 25 | 73 | 153 | 151 | 0 |
| default | prototype | 25 | 73 | 152 | 151 | 0 |
| generated | stock | 0 | 0 | 0 | 0 | 0 |
| generated | prototype | 0 | 0 | 1 | 0 | 0 |
| compiler | stock | 0 | 0 | 5 | 5 | 0 |
| compiler | prototype | 0 | 0 | 5 | 5 | 0 |
| mixed | stock | 0 | 0 | 0 | 0 | 0 |
| mixed | prototype | 0 | 0 | 0 | 0 | 0 |

## Which final outcomes changed

Each row groups case IDs by the final signal reported by the two runners. A missing case and an observed case without a final signal are counted separately. The example is the first case ID alphabetically in the group.

| Suite | C++ runner | C++ final | Rust final | Cases | Example case |
|---|---|---|---|---:|---|
| default | stock | passed | gap | 137 | `tests/bugs/gh-7499.slang (cpu)` |
| default | stock | ignored | case absent | 40 | `tests/autodiff/dynamic-dispatch-higher-order.slang.1 (cuda)` |
| default | stock | passed | case absent | 33 | `tests/bugs/texture2d-gather.hlsl (dx11)` |
| default | stock | case absent | ignored | 14 | `tests/bugs/texture2d-gather.hlsl.1 (metal)` |
| default | stock | passed | failed | 13 | `tests/bugs/gh-11858-malformed-utf8.slang` |
| default | stock | case absent | gap | 7 | `tests/bugs/texture2d-gather.hlsl` |
| default | stock | case absent | passed | 4 | `tests/compute/performance-profile.slang` |
| default | stock | passed | ignored | 1 | `tests/language-feature/switch-fallthrough/fallthrough-target-legalization.slang.1` |
| default | prototype | passed | gap | 137 | `tests/bugs/gh-7499.slang (cpu)` |
| default | prototype | ignored | case absent | 40 | `tests/autodiff/dynamic-dispatch-higher-order.slang.1 (cuda)` |
| default | prototype | passed | case absent | 33 | `tests/bugs/texture2d-gather.hlsl (dx11)` |
| default | prototype | case absent | ignored | 14 | `tests/bugs/texture2d-gather.hlsl.1 (metal)` |
| default | prototype | passed | failed | 13 | `tests/bugs/gh-11858-malformed-utf8.slang` |
| default | prototype | case absent | gap | 7 | `tests/bugs/texture2d-gather.hlsl` |
| default | prototype | case absent | passed | 4 | `tests/compute/performance-profile.slang` |
| default | prototype | passed | ignored | 1 | `tests/language-feature/switch-fallthrough/fallthrough-target-legalization.slang.1` |
| compiler | stock | passed | failed | 3 | `tests/bugs/gh-11858-malformed-utf8.slang` |
| compiler | stock | passed | gap | 1 | `tests/cpp-compiler/simple-c-compile.c` |
| compiler | stock | passed | ignored | 1 | `tests/language-feature/switch-fallthrough/fallthrough-target-legalization.slang.1` |
| compiler | prototype | passed | failed | 3 | `tests/bugs/gh-11858-malformed-utf8.slang` |
| compiler | prototype | passed | gap | 1 | `tests/cpp-compiler/simple-c-compile.c` |
| compiler | prototype | passed | ignored | 1 | `tests/language-feature/switch-fallthrough/fallthrough-target-legalization.slang.1` |

## Native work issued by the two prototypes

The event streams identify the RPC method of each dispatch, including replays. Different per-case method sequences establish a workload difference. Matching method sequences leave tool arguments and work inside each request unverified. A whole-run time includes all differing cases, even when a subset of cases agrees.

| Suite | C++ dispatches | Rust dispatches | Cases with different dispatch sequences | Cases with dispatches and no corresponding ledger entry | Per-case evidence |
|---|---:|---:|---:|---:|---|
| default | 21278 | 21217 | 48 | 0 | [default ledger](default-signals.jsonl.gz) |
| generated | 6881 | 6880 | 1 | 0 | [generated ledger](generated-signals.jsonl.gz) |
| compiler | 5911 | 5910 | 3 | 0 | [compiler ledger](compiler-signals.jsonl.gz) |
| mixed | 168 | 168 | 0 | 0 | [mixed ledger](mixed-signals.jsonl.gz) |

The run archives retain the protocols, executable digests, process-tree samples and raw coordinator events. [Run archives](../arms/index.json) · [Machine-readable comparison](summary.json)

A separate functional capture checked native arguments and render outputs for the mixed control. [Mixed-control request comparison](mixed-wire/README.md)
