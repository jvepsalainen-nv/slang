# Rust slang-test trial runner

[Runner design and test flow](review/design.md) · [Full-suite comparison and CPU utilization chart](review/comparison.md)

Build this experimental runner in a checkout with the Slang submodules populated. The C++ test runner remains the production entry point.

```sh
cargo build --release --locked --manifest-path tools/slang-test-rs/Cargo.toml
```

If the worktree shares a different checkout's external dependencies, set `SLANG_EXTERNAL_DIR` to that checkout's `external` directory. The bridge compiles with a C++20 compiler and the Slang headers from the pinned checkout. Place the existing compiled Slang tools and plugins in their original distribution layout, including the sibling `lib` directory on Linux.

From the fixture root, set `SLANG_TEST_BIN` to the native distribution's absolute `bin` path or pass `--bin-dir`. A focused run looks like this on Linux. On Windows the binary has an `.exe` suffix.

```sh
/path/to/slang-test-rs -use-test-server -server-count 4 -api cpu+llvm tests/initializer-list/ --events attempts.jsonl
```

For a local shadow invocation, set `SLANG_TEST_BIN` to the native distribution and invoke `python /path/to/trial/select_runner.py` with the usual test arguments from the fixture directory. The default runs stock C++. Set `SLANG_TEST_RUNNER=rust` and `SLANG_TEST_RUST_EXE` to select the Rust executable. Set `SLANG_TEST_RUNNER=cpp` to return to the same native binary and fixtures. All production workflows continue to invoke C++ directly.

Rust discovers file directives, expands target routes, loads both unit registries, drives native test-server processes and evaluates compiler output and compute readbacks. Small native adapters call the compiler backend probe, unit registry and LLVM FileCheck interfaces and assign Windows workers to Job Objects. Missing command implementations return a migration-gap verdict and a failing run. Native unit tests can themselves invoke other executables as part of their existing test logic.

The default mode keeps a worker for its scheduling phase. `--batch-size N` recycles it after at least N completed cases, at a file boundary. `--gpu-workers` and `--cpu-workers` limit requests in their respective categories within the total `-server-count` pool. Each source file's directives stay together and in order. `-disable-retries` disables the outer test retry. The worker transport still distinguishes a lost connection on a warm worker from the same request failing again on a fresh worker. The event file records manifest, dispatch, RPC, attempt, final result and worker lifecycle records. A hard coordinator kill requires the measurement supervisor's manifest reconciliation to identify unfinished cases.

## Local comparisons

`trial/local_suite.py` stages separate trees from the fixture checkout, records process-tree elapsed time and peak memory, and produces case-level ledgers. All three arms receive the same native binaries. A uses C++, B uses persistent Rust workers, and C enables Rust worker recycling and separate concurrency limits. A red native result is preserved.

```text
python tools/slang-test-rs/trial/local_suite.py SOURCE NATIVE_BIN RUST_EXE OUTPUT --suite default --order CAB
```

Use a fresh output directory for each invocation. `--suite docs` runs the complete generated corpus and its expected-failure list. `--suite cpu` runs the default tree with CPU and LLVM enabled. On Linux the supervisor needs a writable cgroup v2 with the memory controller enabled. A privileged supervisor can pass `--user USER` to launch all tested executables unprivileged. Windows uses a fresh Job Object, captures peak job-wide committed bytes, and samples native worker private bytes every two seconds. Linux reports cgroup v2 `memory.peak`, which includes charged file cache. The current comparison gives all arms the same GPU concurrency ceiling as their total worker count. To reproduce the earlier survey's half-pool cap, add `--gpu-workers 4` for the default tree or `--gpu-workers 2` for generated tests.

`trial/local_slice.py run SOURCE NATIVE_BIN RUST_EXE OUTPUT` collects five alternate-order Windows repetitions on the initializer-list corpus. It includes a native whole-file batching control. `trial/controls.py` exercises paired result-checker and real worker-loss controls. `trial/transport_controls.py` exercises deliberately malformed, hanging and cancelled workers. Its Linux cancellation test also detects surviving descendants when the standalone coordinator is forcibly killed. `trial/resource_control.py` confines a synthetic worker to a 96 MiB Linux cgroup to test repeated resource-limit termination.

Compare `parity-B.jsonl` and `parity-C.jsonl` before interpreting runtimes. The summary distinguishes changed final verdicts, missing IDs, first attempts and transport failures. The generated CPU/LLVM and GPU routes, unsupported handlers, cancellation behavior and platform-dependent prerequisites are still under evaluation. Invoking the existing `slang-test` binary restores C++ behavior immediately.

To investigate a full Windows run, use `trial/parallel_study.py full SOURCE NATIVE_BIN RUST_EXE OUTPUT --baseline ORIGINAL_FULL_RESULTS`. It reuses the original eight-worker persistent and bounded measurements and runs the two missing combinations of GPU concurrency and worker lifetime. It validates the frozen fixture and executable identities before timing. The separate `scale` experiment measures both coordinators on the same fixtures at one, four, eight and sixteen workers. Its ledger-offset samples estimate outstanding RPCs over time. Windows Job Object CPU accounting separates coordinator CPU time from total process-tree CPU time.

`trial/matched_limits.py compile SOURCE NATIVE_BIN RUST_EXE OUTPUT --manifest FULL_RUST_EVENTS` measures compiler-only cases from the full default tree at 4, 8 and 16 workers with the stock C++ coordinator as baseline. Its `full` action measures both coordinators on the full tree at 4, 8 and 16 workers. The `docs` action runs the complete generated corpus and both unit modules at 8 and 16 workers. For an equal mixed CPU/GPU limit, build a side-by-side C++ coordinator with `trial/build_native_limit.py SOURCE NATIVE_BIN BUILD_OUTPUT`, then use `matched_limits.py class SOURCE NATIVE_BIN RUST_EXE OUTPUT --gpu 4 --native BUILD_OUTPUT/Release/bin/slang-test-capped.exe`. The latter runs an uncapped C++ calibration and validates the enforced limit.

`trial/ellie_trial.py SOURCE NATIVE_BIN RUST_EXE STI_EXE OUTPUT` compares the published Slang Test Interceptor to both coordinators on the full Windows default suite with outer retries disabled. The run records every 250 ms scheduler snapshot and two-second live CPU and GPU samples in the supervision logs. Use `trial/activity_report.py EVIDENCE_ROOT` to summarize the full runs and `trial/plot_activity.py EVIDENCE_ROOT` with ReportLab and PDFium installed to draw the stock C++ and independent Rust CPU and concurrency histories against elapsed seconds.

## Scheduling experiment

The production-trial measurements use the frozen executable at revision 99cc0732a. A follow-up build accepts `--schedule-order PATH` for an explicit JSON array of file paths and unit registry keys. It prioritizes whole groups within the file and unit phases and preserves directive order inside each file. Unlisted groups retain their relative order. Without the option, discovery and scheduling follow the trial defaults.

Run `python tools/slang-test-rs/trial/ideal_runtime.py EVIDENCE_ROOT` on the matched full-suite measurements to write the runtime model and the rank list derived from the eight-worker trace. On Windows, `python tools/slang-test-rs/trial/order_trial.py EVIDENCE_ROOT SOURCE NATIVE_BIN` builds the follow-up with Cargo and compares both schedules at 16 workers on fresh fixtures. Use a Cargo environment with the locked dependencies already cached. Each pair produces a per-ID verdict comparison.

The archived schedule-order binary uses the runner sources at commit `54dfe28da`. The two four-worker cohorts use the frozen `99cc0732a` executable. Run `python tools/slang-test-rs/trial/four_core_trial.py EVIDENCE_ROOT SOURCE NATIVE_BIN` to collect fresh profiles. It pins the whole job to four distinct high-performance cores in the first cohort and leaves CPU affinity unrestricted in the second. Both use four native workers and disable outer retries to match the eight- and sixteen-worker profiles.

Run `python tools/slang-test-rs/trial/repeat_full.py EVIDENCE_ROOT SOURCE NATIVE_BIN FROZEN_RUST_EXE` for the five alternating default-suite repetitions at eight workers with production retries. The separate `check_candidate_repairs.py EVIDENCE_ROOT SOURCE NATIVE_BIN` command builds the follow-up checker and validates UTF-16 inputs, expected compute failures and stale readbacks against the stock runner.

Add `--suite docs` to the repeated Windows comparison to run five complete generated suites at four workers. To reproduce the separate Windows first-launch experiment, invoke `local_suite.py SOURCE NATIVE_BIN FROZEN_RUST_EXE OUTPUT --suite default --order ACB --first-run`. Each arm starts with empty private temp, CUDA, GL and XDG directories. The OS page cache and driver caches outside those directories retain host state. The WSL equivalent is `wsl_repetitions.py TRIAL_REPO EVIDENCE_ROOT SOURCE LINUX_SDK_AREA LINUX_USER --first-run` from Windows. This runs the CPU/LLVM suite in BAC order while sharing the workstation measurement lock with the Windows trials.

For the full-suite checker replays, pass the repaired binary that `check_candidate_repairs.py` leaves in its output directory to `local_suite.py`. Use `--suite default --order BA` and `--suite docs --order AB` in separate directories. Each pair produces a native log, Rust event stream, process-tree measurements and a per-case comparison.

To reproduce the startup comparison on Windows, use the completed `matched-full` and `matched-docs` eight-worker traces with their corresponding event offsets. Build the serial Release runner from `db6884e04` and the parallel Release runner from the branch. Use the same native bin directory for both.

```powershell
New-Item -ItemType Directory -Force "$evidence/startup-scheduling"
python trial/make_schedule.py "$evidence/matched-full" 1-B8 "$evidence/startup-scheduling/default-order.json" --split-before tests/neural/
python trial/make_schedule.py "$evidence/matched-docs" 1-B8 "$evidence/startup-scheduling/docs-order.json"
python trial/startup_trial.py $evidence $source $nativeBin $serialRust $parallelRust
python trial/startup_trial.py $evidence $source $nativeBin $serialRust $parallelRust --four-workers
python trial/startup_report.py "$evidence/startup-scheduling" review
```

Run these commands from the crate directory with the path variables set to the local artifacts. The report renderer uses ReportLab and PDFium. Each comparison uses four separate fixtures for stock C++, serial Rust discovery, parallel Rust discovery with the original file order, and parallel Rust discovery with history order.
