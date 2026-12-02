# Independent C++ test coordinator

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
| External benchmark, fault injections and CPU charts | [Measurement](measure.py) · [Fault controls](faults.py) · [Plotting](plot.py) |

## Build and reproduce locally

With an initialized Slang source build on Windows or Linux, explicitly build the `slang-test-cpp` target. The measured Windows executable was linked against the archived Release SDK. The following PowerShell builds that configuration and runs the fixed matrix in a new directory. It assumes the workstation checkout names and saved Release distribution recorded in the [stock protocol](review/baseline/default/protocol.json). Run from the C++ review checkout.

```powershell
$trial = 'tools/slang-test-cpp'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
$archive = '../output/rust-runner/production-trial'
$dist = Join-Path $env:TEMP 'slang-suite-study-febf6319fcac45ccb72a8a02ee24d532/ci/Release/bin'
$out = '../output/cpp-runner/reproduction'
$frozen = "$out/coordinator-source"
git worktree add --detach $frozen 25881a7a2c0b418895a4d7bbd90747aa0bea7eb9
python -B "$frozen/tools/slang-test-cpp/build.py" --bin $dist --external ../slang/external --harness $harness --out "$out/candidate"
$exe = "$out/candidate/Release/bin/slang-test-cpp.exe"
foreach ($suite in 'default', 'generated') {
    $dir = "$out/resources-$suite-8"
    python -B "$trial/measure.py" --source ../slang --harness $harness --bin $dist --runner $exe --out $dir --suite $suite --workers 8 --order resources
    python -B "$trial/profile_run.py" $dir
}
python -B "$trial/matrix.py" --source ../slang --harness $harness --bin $dist --candidate $exe --rust "$archive/slang-test-rs-99cc0732a.exe" --selection "$archive/matched-compiler-tree/include-files.txt" --calibration $out --out "$out/paired"
```

Measured cost histories reflect the calibration machine. Supply the archived histories to reproduce the original priority order exactly. Each matrix arm records the executable and history hashes, command line, fixture revision, host topology, affinity and cache policy. The shared workstation mutex covers fixture staging, execution and cleanup. Full-suite timing uses fresh fixture roots scratch-allocated underneath the system temp directory. The Linux SDK build command is documented by `build_linux.py --help`. Linux was used for process-supervision tests.

After measurement, `archive_evidence.py arms ROOT DESTINATION HARNESS` packages each run's protocol, console, verdicts and available process-tree samples. It also includes every recorded C++ and Rust event stream, so scheduling, retry and cleanup claims can be checked from the downloaded archives. The compiler-only overhead control deliberately disables events in its uninstrumented runs.

To verify a downloaded review checkout, run `python -B tools/slang-test-cpp/verify_archives.py`. This checks the whole-file SHA-256 of every published ZIP, then reads each contained file and compares its size and digest with the archive manifest. The five single-executable archives use their separate executable manifest. The check works offline with Python 3.11 or later. [Archive inventory](review/verification/all-archives.json)

Run `rust_signal.py MATRIX OUTPUT` to compare the saved Rust executable with both C++ runners. The report checks selected IDs, first and final outcomes and final-report counts. For the two prototypes it also compares each case's ordered sequence of native RPC methods, including transport replays. A method difference establishes different native workloads. Equal method sequences alone cannot establish equal tool arguments or equal work inside each request.

`verify_measurements.py MATRIX PHYSICAL SERVER OUTPUT` checks each complete command against the planned selection, worker count, retry and scheduling options, and validates cache and sampling settings. It checks CPU allocations, native binary identities and cleanup, then compares process-launch and verified-empty timestamps across the three experiments. Add `--rehash-harness PATH` on the trial machine to verify the current binaries, compiler selection file and measured cost histories under the shared workstation lock. The 13 `EXECUTABLE` test programs are derived from the pinned suite's directives and recorded as generated outputs. [Verification script](verify_measurements.py)

After the matrix completes, generate the paired console, utilization and memory report with `python -B "$trial/results.py" "$out/paired" "$out/review"`. To compare retained outputs across the entire staged fixture, run `python -B "$trial/fixture_outputs.py" "$out/paired" ../slang "$out/whole-fixture" $harness`. This checks the selected test tree and changes elsewhere in each fixture, including the native units’ replay directories. It excludes the external dependency junction installed during staging. Every changed path has its Git blob ID or an explicit absence. Raw differences can include fixture paths, nondeterministic outputs and required test products. The separate output controls examine those causes.

To reproduce the scheduling review once the matrix finishes, analyze the three policy runs for each suite. The `r1` arm uses the measured cost history. The resulting report compares wall time, startup, eligible work, file-phase drain and fixed-cohort outcomes against the first stock repetition.

```powershell
foreach ($suite in "default", "generated") {
    foreach ($order in "compatible", "resources", "r1") {
        $arm = "$suite-8-$order-prototype"
        python -B "$trial/review_analysis.py" "$out/paired/$arm" ../slang "$out/analysis/$arm" $harness
    }
}
python -B "$trial/scheduling_review.py" $out "$out/review/scheduling"
```

## Coordinator and native boundary

| Responsibility | Implementation |
|---|---|
| Discovery and admission | The coordinator enumerates and sorts file names, then prepares native directives while workers consume a bounded queue of at most `max(64, 8 × slots)` groups. Preparation can discover API capabilities. Directives stay ordered on one slot for the full file. File tests, Slang units, gfx units and deferred retries have separate phases. |
| Fixture semantics | The adapter in `tools/slang-test/slang-test-main.cpp` uses native directive expansion, category/API filtering, command execution, reporting, expected-failure and FileCheck logic. Both unit registries supply native names and functions. The compiler, tool DLLs and native server are shared inputs for all coordinators. |
| Scheduling | `--cpp-schedule compatible` admits the first eligible group in native input order. `resources` interleaves device and CPU work. `history --cpp-history FILE` also orders files and units by measured service time. Waiting groups regain priority after twice the slot count in admissions if eligible. A device permit covers the entire group. `--cpp-device-permits N` controls the cap. The primary trial sets the cap equal to the worker count. |
| Output dependencies | The whole group reserves its normalized declared output paths. The three replay units also reserve their common directory. Successful compiler requests that forward a declared `-o` must produce a fresh timestamp or create the output. Module producers retain bytes and a SHA-1 for verification before subsequent directives and restoration on deferred retry. |
| Native process isolation | A worker slot runs one native request at a time. The persistent mode amortizes compiler-session setup and DLL loading. The fully isolated mode retires the server per request. Stock JSON-RPC 2.0 messages and Content-Length framing are retained. The transport validates IDs, result fields, frame bounds and deadlines and drains stderr independently. |
| Process ownership | Windows atomically places each worker in a kill-on-close Job Object and the coordinator owns a separate outer job for helpers. Linux launches a guardian for each worker, uses a dedicated process group, watches for parent death and reaps orphaned descendants. The full-suite sampler has an independent Windows Job Object to verify cleanup externally. |
| Recovery and accounting | Each dispatch carries a run, case, outer attempt, worker generation, request ID and ordinal. Eligible transport loss gets one fresh-generation replay. A deadline, cancellation or failed write ends that attempt. Repeated transport faults quarantine the case, fail the run, and allow unrelated work to drain. Native unit retries and the native threshold of 16 pending file failures apply separately. The coordinator checks selected IDs against terminal dispositions. |

The pool cap bounds simultaneous work, and the sampler measures whole-tree peak commit. The admission policy uses fixed caps. The scored coordinator reserves declared output paths and the directory shared by three replay units. The later source also reserves the debug-sidecar scan shared by two native units. Dynamic tool side effects and imports outside a producing file require a separate inventory before generalizing this contract to other suites. [Sidecar dependency and validation](review/supervision/sidecar-interleaving/README.md)

## Process and protocol diagnostics

Run `python -B tools/slang-test-cpp/faults.py EXECUTABLE NEW_DIRECTORY` on an idle host. The default order uses seeds 17, 17 and 31. Cases use the public runner CLI and a protocol double. The forced-death case waits for a live worker and descendant before killing the coordinator. The outer monitor records any selected case that could no longer be finalized and checks the recorded PIDs. A separate `isolation_controls.py` exercises real replay units, missing and stale declared outputs, and the same-fixture switch to stock.

For a real run, pass `--cpp-events PATH` once with a fresh file. The per-request trace gives write time, time until the first response byte, subsequent reads and decode time. The time to the first byte includes native work, scheduling, server-side serialization and transport. Attribution to compilation, GPU synchronization, I/O or another process requires a separate native-server profile with identical instrumentation on both arms.
