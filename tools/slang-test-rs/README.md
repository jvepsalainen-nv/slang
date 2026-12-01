# Rust slang-test trial runner

Build this experimental runner in a checkout with the Slang submodules populated. The C++ test runner remains the production entry point.

```sh
cargo build --release --locked --manifest-path tools/slang-test-rs/Cargo.toml
```

If the worktree shares a different checkout's external dependencies, set `SLANG_EXTERNAL_DIR` to that checkout's `external` directory. The bridge compiles with a C++20 compiler and the Slang headers from the pinned checkout. Place the existing compiled Slang tools and plugins in their original distribution layout, including the sibling `lib` directory on Linux.

From the fixture root, set `SLANG_TEST_BIN` to the native distribution's absolute `bin` path or pass `--bin-dir`. A focused run looks like this on Linux. On Windows the binary has an `.exe` suffix.

```sh
/path/to/slang-test-rs -use-test-server -server-count 4 -api cpu+llvm tests/initializer-list/ --events attempts.jsonl
```

Rust discovers file directives, expands target routes, loads both unit registries, drives native test-server processes and evaluates compiler output and compute readbacks. Small native adapters call the compiler backend probe, unit registry and LLVM FileCheck interfaces and assign Windows workers to Job Objects. Missing command implementations return a migration-gap verdict and a failing run. Native unit tests can themselves invoke other executables as part of their existing test logic.

The default mode keeps a worker for its scheduling phase. `--batch-size N` recycles it after at least N completed cases, at a file boundary. `--gpu-workers` and `--cpu-workers` limit requests in their respective categories within the total `-server-count` pool. Each source file's directives stay together and in order. `-disable-retries` disables the outer test retry. The worker transport still distinguishes a lost connection on a warm worker from the same request failing again on a fresh worker. The event file records manifest, dispatch, RPC, attempt, final result and worker lifecycle records. A hard coordinator kill requires the measurement supervisor's manifest reconciliation to identify unfinished cases.

## Local comparisons

`trial/local_suite.py` stages separate trees from the fixture checkout, records process-tree elapsed time and peak memory, and produces case-level ledgers. All three arms receive the same native binaries. A uses C++, B uses persistent Rust workers, and C enables Rust worker recycling and separate concurrency limits. A red native result is preserved.

```text
python tools/slang-test-rs/trial/local_suite.py SOURCE NATIVE_BIN RUST_EXE OUTPUT --suite default --order CAB
```

Use a fresh output directory for each invocation. `--suite docs` runs the complete generated corpus and its expected-failure list. `--suite cpu` runs the default tree with CPU and LLVM enabled. On Linux the supervisor needs a writable cgroup v2 with the memory controller enabled. A privileged supervisor can pass `--user USER` to launch all tested executables unprivileged. Windows uses a fresh Job Object, captures peak job-wide committed bytes, and samples native worker private bytes every two seconds. Linux reports cgroup v2 `memory.peak`, which includes charged file cache.

`trial/local_slice.py run SOURCE NATIVE_BIN RUST_EXE OUTPUT` collects five alternate-order Windows repetitions on the initializer-list corpus. It includes a native whole-file batching control. `trial/controls.py` exercises paired result-checker and real worker-loss controls. `trial/transport_controls.py` exercises deliberately malformed, hanging and cancelled workers. Its Linux cancellation test also detects surviving descendants when the standalone coordinator is forcibly killed. `trial/resource_control.py` confines a synthetic worker to a 96 MiB Linux cgroup to test repeated resource-limit termination.

Compare `parity-B.jsonl` and `parity-C.jsonl` before interpreting runtimes. The summary distinguishes changed final verdicts, missing IDs, first attempts and transport failures. The generated CPU/LLVM and GPU routes, unsupported handlers, cancellation behavior and platform-dependent prerequisites are still under evaluation. Invoking the existing `slang-test` binary restores C++ behavior immediately.
