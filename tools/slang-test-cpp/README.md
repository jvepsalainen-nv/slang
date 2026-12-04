# Independent C++ test coordinator

The stock integration exposes the pipe and scheduling changes through the existing `slang-test` executable. The matched-core experiment compares that port with frozen stock and the independent prototype on the full default suite in Release and Debug. [Four production patches and controls](review/stock-ports/README.md) · [Three-runner core sweep](review/stock-ports-default-core-sweep/README.md) · [Full-suite device-key ordering on upstream and the four patches](review/tot-device-order/README.md)

The independent prototype also ran the full suite with whole-file and individual render-request ordering. Across ten Windows Release runs, the current executable averaged 377.73 seconds and request-level key ordering averaged 378.13 seconds. Whole-file ordering reduced sampled peak GPU memory in both comparisons. The review retains the existing default scheduling policy. [Standalone device-order trial, correctness and crash controls](review/prototype-device-order/README.md)

The blocking-read review includes every 1/2/4/8/16-server full-suite comparison on eight physical cores and the exit-status reproduction. The subsequent local CI-configuration trial evaluates the fixes for unframed worker output and recording isolation. [Blocking-read full suites](review/blocking-default/README.md) · [Corrected Release and Debug comparisons and rollout decision](review/rollout-corrections/ci-results.md)

The trial executable drives the same native test servers, compiler DLLs, unit registries, FileCheck expectations and render tools as the pinned stock Release. The production gate is `slang-test`. The review target is opt-in. The [trial plan](PLAN.md) defines the eight-core experiment and the promotion criteria.

The local trial report links the baseline, worker supervision results, native-server investigations and retained-output comparisons. [Trial report](review/comparison.md)

The design explains the measured costs of preparing work, waking workers and choosing execution order, along with isolation guarantees and the crash-recovery policy. [Coordinator design](DESIGN.md)

On Windows, install the coordinator and its matching `test-server.exe` together. The prototype requests blocking stdin reads when it launches a native worker. Stock uses its existing input policy. The framing parser handles buffered messages, split frames and EOF in both modes.

## Where to review the implementation

The runner is a C++20 executable. The CMake target compiles the new coordinator together with the existing C++ directive parser, expectation checks and reporter. Python drives the experiments from outside the measured process tree. [Native build target](CMakeLists.txt) · [Stock driver integration](../slang-test/slang-test-main.cpp)

| Review subject | Files |
|---|---|
| Discovery, bounded source reads, group ordering and admission | [coordinator.cpp](coordinator.cpp) |
| Output provenance and freshness | [artifacts.cpp](artifacts.cpp) |
| Worker requests, replies, replay and quarantine | [worker.cpp](worker.cpp) |
| Process creation, pipes and descendant cleanup | [Windows](worker-process-win.cpp) · [Linux](worker-process-linux.cpp) |
| Blocking stdin and native request execution | [test-server-main.cpp](../test-server/test-server-main.cpp) |
| External benchmark, fault injections and CPU charts | [Measurement](../slang-test-cpp-review/measure.py) · [Fault controls](../slang-test-cpp-review/faults.py) · [Plotting](../slang-test-cpp-review/plot.py) |

## Build and reproduce locally

From a configured Slang build, build the native target with `cmake --build <build-dir> --config Release --target slang-test-cpp`. Run the resulting `slang-test-cpp` executable from the fixture root with the usual native test arguments, for example `slang-test-cpp -use-test-server -server-count 8`. Install the matching native worker alongside the coordinator.

The external tools for staging, measurement, fault injections and offline verification live in a sibling directory. The trial protocols, charts and result archives remain at their published paths. [Review tools and reproduction commands](../slang-test-cpp-review/README.md) · [Trial evidence](review/comparison.md)

## Coordinator and native boundary

| Responsibility | Implementation |
|---|---|
| Discovery and admission | The coordinator enumerates and sorts file names, then prepares native directives while workers consume a bounded queue of at most `max(64, 8 × slots)` groups. Preparation can discover API capabilities. Directives stay ordered on one slot for the full file. File tests, Slang units, gfx units and deferred retries have separate phases. |
| Fixture semantics | The adapter in `tools/slang-test/slang-test-main.cpp` uses native directive expansion, category/API filtering, command execution, reporting, expected-failure and FileCheck logic. Both unit registries supply native names and functions. The compiler, tool DLLs and native server are shared inputs for all coordinators. |
| Scheduling | `--cpp-schedule compatible` admits the first eligible group in native input order. `resources` interleaves device and CPU work. `history --cpp-history FILE` also orders files and units by measured service time. Waiting groups regain priority after twice the slot count in admissions if eligible. A device permit covers the entire group. `--cpp-device-permits N` controls the cap. The primary trial sets the cap equal to the worker count. |
| Output dependencies | The whole group reserves its normalized declared output paths. The three replay units also reserve their common directory. Successful compiler requests that forward a declared `-o` must produce a fresh timestamp or create the output. Module producers retain bytes and a SHA-1 for verification before subsequent directives and restoration on deferred retry. |
| Native process isolation | A worker slot runs one native request at a time. The persistent mode amortizes compiler-session setup and DLL loading. The fully isolated mode retires the server per request. Stock JSON-RPC 2.0 messages and Content-Length framing are retained. The transport validates IDs, result fields, frame bounds and deadlines and drains stderr independently. |
| Process ownership | Windows atomically places each worker in a kill-on-close Job Object and the coordinator owns a separate outer job for helpers. Linux launches a guardian for each worker, uses a dedicated process group, watches for parent death and reaps orphaned descendants. The full-suite sampler has an independent Windows Job Object to verify cleanup externally. |
| Recovery and accounting | Each dispatch carries a run, case, outer attempt, worker generation, request ID and ordinal. Eligible transport loss gets one fresh-generation replay. A deadline, cancellation or failed write ends that attempt. Repeated transport faults quarantine the case, fail the run, and allow unrelated work to drain. Unit retries and deferred file retries are separate. With retries enabled, the current source retries pending file failures when their count is at most 100 in a `_DEBUG` build or 16 otherwise. The coordinator checks selected IDs against terminal dispositions. [Shared retry limit](../slang-test/options.h) |

The frozen independent executable in the Release and Debug timing sweep predates the shared retry limit. In the 17-file Debug control, stock and the four-patch port retried all 17 failures. The frozen prototype retried none, and all three reported the same final failures. [Per-case retry evidence](review/stock-ports/file-retry-boundary.json)

The pool cap bounds simultaneous work, and the sampler measures whole-tree peak commit. The admission policy uses fixed caps. The scored coordinator reserves declared output paths and the directory shared by three replay units. The later source also reserves the debug-sidecar scan shared by two native units. Dynamic tool side effects and imports outside a producing file require a separate inventory before generalizing this contract to other suites. [Sidecar dependency and validation](review/supervision/sidecar-interleaving/README.md)

## Process and protocol diagnostics

Run `python -B tools/slang-test-cpp-review/faults.py EXECUTABLE NEW_DIRECTORY` on an idle host. The default order uses seeds 17, 17 and 31. Cases use the public runner CLI and a protocol double. The forced-death case waits for a live worker and descendant before killing the coordinator. The outer monitor records any selected case that could no longer be finalized and checks the recorded PIDs. A separate `isolation_controls.py` exercises real replay units, missing and stale declared outputs, and the same-fixture switch to stock.

For a real run, pass `--cpp-events PATH` once with a fresh file. The per-request trace gives write time, time until the first response byte, subsequent reads and decode time. The time to the first byte includes native work, scheduling, server-side serialization and transport. Attribution to compilation, GPU synchronization, I/O or another process requires a separate native-server profile with identical instrumentation on both arms.
