# Review tools for the C++ test runner

This directory contains the external benchmark harness, fixture and fault controls, output audits and chart generators. The native runner and its CMake build target live in the sibling C++ source directory. [Production sources](../slang-test-cpp/README.md) · [Implementation design](../slang-test-cpp/DESIGN.md) · [Published trial results](../slang-test-cpp/review/comparison.md)

| Task | Entry point |
|---|---|
| Reproduce the stock-only patch series and its focused controls | [Porting and validation](../slang-test-cpp/review/stock-ports/reproduction.md) |
| Compare stock, the prototype and the port on the full default suite at 1–16 physical cores in Release and Debug | [Three-way sweep](stock_port_core_sweep.py) · [Case and native workload audit](stock_port_core_review.py) |
| Build the native Windows candidate against the pinned Release SDK | [build.py](build.py) |
| Run both full suites on the fixed eight-core allocation at 1, 2, 4, 8 and 16 servers | [blocking_matrix.py](blocking_matrix.py) |
| Pair each server count with the same number of physical cores | [matched_core_sweep.py](matched_core_sweep.py) |
| Run the Windows CI CPU and T4 selections locally with fixed SDKs | [ci_config_trial.py](ci_config_trial.py) |
| Audit CI selections, case sequences, outputs, phase occupancy and process lifetimes | [ci_config_review.py](ci_config_review.py) |
| Join assignment events to process-tree CPU samples and bound possible scheduling gains | [schedule_headroom.py](schedule_headroom.py) · [Report and chart](headroom_report.py) |
| Compare case ledgers, fixture changes, native outputs and replay files | [blocking_review.py](blocking_review.py) |
| Exercise worker loss, malformed replies, timeouts and descendant cleanup | [faults.py](faults.py) |
| Verify published archive hashes without running the native suite | [verify_archives.py](verify_archives.py) |

## Build and reproduce locally

With an initialized Slang source build on Windows or Linux, explicitly build the `slang-test-cpp` target. The measured Windows executable was linked against the archived Release SDK. The following PowerShell builds that configuration and runs the fixed matrix in a new directory. It assumes the workstation checkout names and saved Release distribution recorded in the [stock protocol](../slang-test-cpp/review/baseline/default/protocol.json). Run from the C++ review checkout.

```powershell
$trial = 'tools/slang-test-cpp-review'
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

### One physical core per test server

The matched-core sweep compares the frozen blocking-read candidate and stock on both full suites. Counts of 1, 2, 4 and 8 select performance cores. The 16-core pair uses all eight performance cores plus eight efficiency cores on the trial workstation. Each Windows job and its descendants share the selected processors. The recorded job affinity and coordinator affinity must match the requested mask. Each suite uses its preselected eight-on-eight pair from the fixed matrix.

Run the fixed blocking matrix and its pair audits first. The matched sweep reuses the staged binaries and cost histories by hash. Keep the fixed matrix's raw arm directories, staged fixtures, and summary alongside the new evidence.

```powershell
$trial = 'tools/slang-test-cpp-review'
$review = 'tools/slang-test-cpp/review'
$fixed = '../output/cpp-runner/blocking-default'
$matched = '../output/cpp-runner/matched-reproduction'
$fixedReview = "$review/blocking-default"
python -B "$trial/matched_core_sweep.py" --source ../slang --harness ../slang-rust-trial/tools/slang-test-rs/trial --fixed $fixed --calibration ../output/cpp-runner/production-trial/v3 --historic ../output/cpp-runner/replay-isolation --out $matched --review "$matched/review" --known "$review/outputs/generated-fixture/primary-replay-matches.json"
python -B "$trial/matched_core_review.py" $matched "$matched/review" $fixed $fixedReview
foreach ($suite in 'default','generated') {
    python -B "$trial/plot.py" "$matched/arms" $suite "$matched/review/$suite-core-utilization.png" --matched-cores --shared-eight "$fixed/arms"
    python -B "$trial/plot.py" "$matched/arms" $suite "$matched/review/$suite-core-utilization-low-slots.png" --matched-cores --shared-eight "$fixed/arms" --slots 1 2
}
```

To verify a downloaded review checkout, run `python -B tools/slang-test-cpp-review/verify_archives.py`. This checks the whole-file SHA-256 of every published ZIP, then reads each contained file and compares its size and digest with the archive manifest. The five single-executable archives use their separate executable manifest. The check works offline with Python 3.11 or later. [Archive inventory](../slang-test-cpp/review/verification/all-archives.json)

### Windows CI configurations

The CPU-tier experiment uses the exact x64 CI flags, the CPU/LLVM selection and the checked-in expected-failure lists. It runs both four and eight servers on four performance cores. The T4 experiment uses the main GPU selection and its separate one-case follow-up on eight performance cores. GPU measurements in the published workstation trial used an RTX 4090. Each arm gets a fresh source fixture and its own SDK product files. [CI decisions and measurements](../slang-test-cpp/review/blocking-default/ci/README.md)

Run the Release controls after preparing the frozen fixed-eight SDKs and measured history. For the Debug controls, extract the provenance scripts from the CI reproducer into the new evidence directory. Run from the C++ checkout, with the original fixture and Rust review harness checked out alongside it. The Debug input script fetches the pinned public Actions artifact and verifies its checksum. Reproduction requires that artifact to remain available. The build script links a native Debug coordinator and worker against its SDK. [Evidence, build overlay and workflow snapshots](../slang-test-cpp/review/blocking-default/ci/reproduction.zip)

```powershell
$trial = 'tools/slang-test-cpp-review'
$ciOut = '../output/cpp-runner/ci-reproduction'
$fixed = '../output/cpp-runner/blocking-default'
$history = '../output/cpp-runner/production-trial/v3/resources-default-8/history.json'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
Expand-Archive "$trial/../slang-test-cpp/review/blocking-default/ci/reproduction.zip" "$ciOut/recorded"
Copy-Item -LiteralPath "$ciOut/recorded/debug_inputs.py","$ciOut/recorded/debug_prototype.py" -Destination $ciOut
$controls = @('--fixed', $fixed, '--source', '../slang', '--harness', $harness, '--history', $history, '--out', $ciOut, '--debug-inputs', "$ciOut/debug-inputs.json")
python -B "$trial/ci_config_trial.py" @controls --config release
python -B "$ciOut/debug_inputs.py"
python -B "$ciOut/debug_prototype.py"
python -B "$trial/ci_config_trial.py" @controls --config debug
python -B "$trial/ci_config_trial.py" @controls --config debug-prototype --debug-prototype "$ciOut/debug-candidate.json"
```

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
