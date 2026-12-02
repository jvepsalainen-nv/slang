# Worker recovery across the measured runs

A transport replay dispatch sends a request on the second transport attempt. The first attempt can fail during startup before sending anything. Outer test retries and ordinary worker replacements at phase boundaries use separate accounting. Stock prints an announcement before attempting a fresh connection. Its console cannot confirm that a second request was sent. A dash means the source does not expose the measurement.

| Run | Evidence | C++ worker generations that dispatched | Rust worker starts | Transport replay dispatches | Stock replay announcements | Processes after cleanup |
|---|---|---:|---:|---:|---:|---:|
| generated-16-r1-prototype | C++ events | 20 | — | 2 | — | 0 |
| generated-16-r1-stock | stock console | — | — | — | 2 | 0 |
| default-16-r1-stock | stock console | — | — | — | 0 | 0 |
| default-16-r1-prototype | C++ events | 16 | — | 0 | — | 0 |
| generated-8-r1-prototype | C++ events | 12 | — | 2 | — | 0 |
| generated-8-r1-stock | stock console | — | — | — | 2 | 0 |
| default-8-r1-stock | stock console | — | — | — | 0 | 0 |
| default-8-r1-prototype | C++ events | 8 | — | 0 | — | 0 |
| generated-4-r1-stock | stock console | — | — | — | 2 | 0 |
| generated-4-r1-prototype | C++ events | 8 | — | 2 | — | 0 |
| default-4-r1-prototype | C++ events | 4 | — | 0 | — | 0 |
| default-4-r1-stock | stock console | — | — | — | 0 | 0 |
| default-8-r2-prototype | C++ events | 8 | — | 0 | — | 0 |
| default-8-r2-stock | stock console | — | — | — | 0 | 0 |
| generated-8-r2-stock | stock console | — | — | — | 2 | 0 |
| generated-8-r2-prototype | C++ events | 12 | — | 2 | — | 0 |
| default-8-r3-stock | stock console | — | — | — | 0 | 0 |
| default-8-r3-prototype | C++ events | 8 | — | 0 | — | 0 |
| generated-8-r3-prototype | C++ events | 12 | — | 2 | — | 0 |
| generated-8-r3-stock | stock console | — | — | — | 2 | 0 |
| default-8-r4-prototype | C++ events | 8 | — | 0 | — | 0 |
| default-8-r4-stock | stock console | — | — | — | 0 | 0 |
| generated-8-r4-stock | stock console | — | — | — | 2 | 0 |
| generated-8-r4-prototype | C++ events | 12 | — | 2 | — | 0 |
| default-8-r5-stock | stock console | — | — | — | 0 | 0 |
| default-8-r5-prototype | C++ events | 8 | — | 0 | — | 0 |
| generated-8-r5-prototype | C++ events | 12 | — | 2 | — | 0 |
| generated-8-r5-stock | stock console | — | — | — | 2 | 0 |
| default-8-reference-rust | Rust events | — | 24 | 1 | — | 0 |
| default-8-cold-stock | stock console | — | — | — | 0 | 0 |
| default-8-cold-prototype | C++ events | 8 | — | 0 | — | 0 |
| default-8-compatible-prototype | C++ events | 8 | — | 0 | — | 0 |
| default-8-resources-prototype | C++ events | 8 | — | 0 | — | 0 |
| generated-8-reference-rust | Rust events | — | 25 | 2 | — | 0 |
| generated-8-cold-stock | stock console | — | — | — | 2 | 0 |
| generated-8-cold-prototype | C++ events | 12 | — | 2 | — | 0 |
| generated-8-compatible-prototype | C++ events | 12 | — | 2 | — | 0 |
| generated-8-resources-prototype | C++ events | 12 | — | 2 | — | 0 |
| compiler-8-control-stock | stock console | — | — | — | 0 | 0 |
| compiler-8-control-prototype | C++ events | 8 | — | 0 | — | 0 |
| compiler-8-control-rust | Rust events | — | 10 | 1 | — | 0 |
| mixed-8-control-stock | stock console | — | — | — | 0 | 0 |
| mixed-8-control-prototype | C++ events | 8 | — | 0 | — | 0 |
| mixed-8-control-rust | Rust events | — | 8 | 0 | — | 0 |
| compiler-8-overhead1-on-stock | stock console | — | — | — | 0 | 0 |
| compiler-8-overhead1-on-prototype | C++ events | 8 | — | 0 | — | 0 |
| compiler-8-overhead1-off-stock | stock console | — | — | — | 0 | 0 |
| compiler-8-overhead1-off-prototype | unavailable | — | — | — | — | 0 |
| compiler-8-overhead2-off-stock | stock console | — | — | — | 0 | 0 |
| compiler-8-overhead2-off-prototype | unavailable | — | — | — | — | 0 |
| compiler-8-overhead2-on-stock | stock console | — | — | — | 0 | 0 |
| compiler-8-overhead2-on-prototype | C++ events | 8 | — | 0 | — | 0 |
| compiler-8-overhead3-on-stock | stock console | — | — | — | 0 | 0 |
| compiler-8-overhead3-on-prototype | C++ events | 8 | — | 0 | — | 0 |
| compiler-8-overhead3-off-stock | stock console | — | — | — | 0 | 0 |
| compiler-8-overhead3-off-prototype | unavailable | — | — | — | — | 0 |

[Fault events and stock console excerpts](worker-faults.jsonl.gz) · [Worker retirement, reservation and cleanup records](summary.json)
