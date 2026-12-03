# Ordering native render requests on the independent coordinator

The experiment changes the selection of individual, already constructed JSON-RPC requests. A logical thread still owns its file, reporter, artifact checks and output reservations through the last case in that file. While separate files are executing, those threads can submit ready render calls to a shared queue. The coordinator leases one physical test-server exclusively for the chosen request, including any native transport replay. The calling thread sends the original frame, validates its reply and resumes the same file. Each file has at most one outstanding call.

## What can enter the queue

The input is the frozen eligibility manifest from the file-order experiment on the same source, SDK and test configuration. It includes audited compute-only files with implicit per-file products. Each calibration record names the real executing file and case and the complete descriptor observed by the renderer. The request manifest maps that file, case and explicit graphics backend to a descriptor rank only when the observations identify a single descriptor on the worker's shared global session. The descriptor includes validation flags, profile, target flags, matrix layout, NVAPI slot and experimental-device flag. Distinct test-server processes retain distinct devices.

At dispatch the broker also checks the actual render command, source argument, owner tags, backend and cache switch. Fully isolated invocations, outer retries, CPU or CUDA calls, startup probes and unclassified work keep their logical thread's home lane. Every file outside the trained set reserves its home for the entire group and waits for any previous loan to complete. Unit and retry groups do the same. The native coordinator still performs its file-level dependency, device-permit and artifact checks. Intentional shuffle and explicit test order reject routed policies. The direct-worker PID guard keeps nested runner invocations outside this experiment.

## Four matched arms

| Arm | File order | Ready render selection | Physical worker choice |
|---|---|---|---|
| Home | Native history | Immediate | Original logical slot |
| Whole file | Frozen eligible-file order after history | Immediate | Original logical slot |
| FIFO | Native history | Oldest currently schedulable request | Prefer an available worker whose last acknowledged descriptor matches, then the home slot, then the first available owner |
| Key | Native history | Prefer a ready request with a warm available worker, then lowest stable descriptor rank, then oldest ticket | Same as FIFO |

FIFO and key allow eight physical owners with eight servers in the primary trial. Both share a coalescing deadline of 1,000 microseconds from the first currently schedulable request of a batch. Both can open the batch early once four eligible calls are ready, or all eligible owners for caps below four. A lone eligible request incurs the deliberate wait in routed arms. Windows timer wakeup and actual worker availability add to measured queue latency. Unclassified fixed-home calls bypass this batching. A ready eligible call bypassed twice the server count by later eligible calls takes priority on its next schedulable selection. A lane waiting for a protected group is unavailable for loans. Pending calls never hold a physical lease.

The key arm may serve a younger request from another file before an older compatible request. Both arms can send a request to a warm worker and both can benefit from that choice. Compare key with FIFO to estimate the incremental effect of ready-request selection. Comparing either routed arm with home includes the queue, coalescing delay and worker choice. The native ten-entry device-cache policy stays in effect in every arm.

## Reproduction and audit

The review installer targets a Windows staged copy containing the prior file-order and renderer instrumentation. Only the independent executable needs rebuilding. The existing instrumented test-server and renderer accept the same frame and emit the same descriptor and cache observations. The prior stock and port experiments use their own immutable binaries.

```text
python -B tools/slang-test-cpp-review/tot_request_order.py install <staged-src>
python -B tools/slang-test-cpp-review/tot_request_order.py calibrate <stock-training-arm> <file-manifest.tsv> <request-manifest.tsv>
python -B tools/slang-test-cpp-review/tot_request_order.py audit <arm-dir> <request-manifest.tsv>
```

Set `SLANG_TOT_DEVICE_RUN_DIR` to a fresh absolute arm directory, `SLANG_TOT_DEVICE_TRAIN=1`, `SLANG_CPP_EVENTS` to its `events.jsonl`, and `SLANG_TOT_REQUEST_MANIFEST` to the frozen request manifest. Select `home`, `fifo` or `key` using `SLANG_TOT_REQUEST_POLICY`. Set `SLANG_TOT_REQUEST_OWNERS=8` for the eight-worker comparison. Set `SLANG_TOT_DEVICE_MANIFEST` only for the whole-file arm. The optional `SLANG_TOT_REQUEST_WINDOW_US` can set a matched FIFO/key deadline from zero through 5,000 microseconds.

The request manifest is headerless TSV with four fields: hex-encoded file, hex-encoded case, numeric backend and descriptor rank. Its JSON sidecar records the descriptors and SHA-256 digests. The saved calibration produced 4,597 graphics request identities, 1,033 eligible files and 17 descriptors. Further runtime guards can reduce coverage.

The ledger gives each managed invocation a ticket. `request_ready` records each eligible ticket, native args, predicted key and logical owner. `request_pick` records the leased lane, its previous acknowledged key, skipped and overtaken tickets, viable queue size and elapsed wait. A dispatch event records both logical and physical slots. The acknowledgment includes the monotonic timestamp sampled immediately before the native worker pipe write. The audit checks the observed write-start order for the cross-file pairs that key selection overtook. Selections whose writes began in the opposite order count only as queue decisions.

The audit also checks worker exclusivity, unclassified lane movement, the eligible request payload multiset, and descriptor matches from the actual renderer PID, file, case and API. For claims about cache reuse, use the renderer's native hit, create and eviction counters. An acknowledged matching descriptor on the same worker is a scheduling hint. It does not establish a cache hit. The full-suite experiment separately compares all case results and products against the frozen control.
