# Porting the native test-runner improvements into stock Slang

[Stock ablation measurements and per-case comparisons](measurements.md) · [Retained native fixture comparisons](fixture-comparisons.json)

The four patches below apply in order to stock commit `783706505ad5635cde24d2f59e6f393bc52d4e95`. They preserve the existing `slang-test` executable, test definitions, expectations, native tools and Content-Length-framed JSON-RPC protocol. The fourth patch is optional. [Patch hashes, affected files and Git trees after each patch](patches/series.json)

| Patch | Change | What to review |
|---|---|---|
| [1. Framed diagnostics and replay isolation](patches/01-framed-diagnostics-and-replay.patch) | Route SPIR-V validation and unit diagnostics through the native reporting channels. Atomically claim each new recording directory. | Fatal diagnostics still reach the test. Concurrent recorders cannot overwrite an existing session. |
| [2. Adaptive shared pipe buffer](patches/02-buffered-pipe-growth.patch) | Grow the live byte buffer geometrically. Increase the requested read size from 1 KiB to at most 64 KiB as real bytes arrive. | Partial headers, adjacent frames, truncation and EOF. A large claimed frame length alone cannot trigger an allocation of that size. |
| [3. Blocking Windows worker input](patches/03-blocking-worker-input.patch) | Add `-blocking-test-server-input` to stock. The worker examines already-buffered requests before sleeping in `ReadFile` on its stdin pipe. | Worker wakeup, buffered messages, parent death and shutdown. It uses the existing Win32 pipe and parent monitor. |
| [4. Optional scheduler and supervisor](patches/04-optional-stock-scheduler.patch) | Link the native coordinator into stock behind `SLANG_ENABLE_EXPERIMENTAL_TEST_SCHEDULER`. Select it at run time with `-dependency-safe-schedule`. Add `-test-schedule-history <path>` for cost ordering. | Up to eight independent source reads, ordered directive parsing, dependency reservations, device permits, crash containment, replay and report accounting. |

The first three patches can ship as a series without adding another scheduler. With patch 4 applied, the CMake switch defaults to `OFF`. An enabled build still uses the stock scheduler unless explicitly selected. The scheduler calls the native Slang test handlers. The existing worker-process boundary, fully isolated spawn mode and file grouping stay available. History ordering changes the priority of ready groups subject to reservations. Build-time and run-time selection allow a reviewer to exercise and roll back each change separately. The production paths are C++. Measurement and fault injection live in the separate review-tool directory. [Coordinator design and isolation boundaries](../../DESIGN.md) · [Measured cost of the old shared reader](../rollout-corrections/README.md)

The [Windows GPU device-cache investigation](gpu-device-cache.md) traces which render-test devices workers retain, the eviction-before-lookup bug, and a two-worker experiment for testing cross-process device creation failures.

## Rollout decision for Windows

**Keep the stock scheduler as the production gate.** Review the framing and recording fixes first, followed by adaptive pipe reads and opt-in blocking worker input. The first patch fixes correctness and was held constant in the timed experiments. In two full generated-suite runs, adding blocking input to the adaptive reader saved 7.75 and 11.99 seconds. The buffered, blocking configuration retained the stock scheduling path. On the local four-core CPU CI selections it took 249.92 s against stock’s 281.32 s in Release and 876.37 s against 920.42 s in Debug. Both comparisons matched stock case histories, audited executables and all 142 normalized recordings. These CPU CI timings cover one run per configuration. [Generated-suite patch comparisons](generated-patch-steps.md) · [Local CI protocols](reproduction.md)

The initial fixture audit flagged three serialization products in each of the seven CPU CI comparisons, including the Release rebuild with the original buffer and scheduler. The four- and eight-server stock references also produced different bytes for those files. For `obfuscated-loc-module.zip`, each embedded module was byte-identical to that run’s stand-alone module, the native compiler produced matching normalized dumps, and every other ZIP member had the same payload. The other two products contained fixture paths. Their native IR and decoded GLSL module matched within each build after the path checks described below. [Per-member and native dump hashes](obfuscated-zip-check.json) · [Retained outputs by arm and path](fixture-comparisons.json)

A four-core stock full-suite run in each build used a 68-byte fixture root, the same width as all seven CPU candidates. In `obfuscated-serialized-module.slang-module`, the complete contents of each of the two Slang input files are immediately followed by that file’s absolute path. Replacing the two fixture-root prefixes with equal-width placeholders made every candidate module byte-identical to the corresponding stock full-suite module. The original four- and eight-server CPU stock controls also matched each other after the same operation on their 72-byte roots. The original cross-width CPU pairing still has differing serialized bytes. [Source hashes, offsets and whole-module digests for each comparison](obfuscated-module-stock-control.json)

A native dump also resolves the cross-width IR comparison. The dump reader requests `obfuscated_serialized_module_shared.slang`. Supplying the original hyphenated source file under that exact name in a private working directory let the frozen compiler read all nine original modules. Each dump exited 0. The complete disassembly matched within each build after replacing the two fixture-root prefixes in the corresponding `DebugSource` paths. The original source SHA-256 and module bytes were checked before calling the reader. To reproduce, copy the retained module as `input.slang-module` and its checked-in dependency under the requested name into an empty directory, then run the arm’s `slangc.exe -dump-module input.slang-module` there and capture stderr. [Per-arm commands and hashes, normalized Release and Debug IR](obfuscated-module-native-ir.json)

For the generated GLSL initializer, all nine original files were reproducible byte-for-byte with the frozen native compiler in their original fixture roots. Each initializer contains a single LZ4-compressed `glsl.slang-module`. After decompression, replacing the one `smod/fdep/str` dependency equal to the absolute fixture path followed by `\glsl` made the complete module identical within each build. The check first rebuilt each ordered RIFF tree with its original value and required byte-for-byte equality, including alignment. Recompiling the separate obfuscated module to a different output location produced different bytes for stock and candidates. Its same-width stock control is reported above. [Full hashes and native commands](serialization-path-check.json) · [GLSL comparison helper](../../../slang-test-cpp-review/serialized_glsl_paths.py)

To repeat the GLSL comparison, run `python tools/slang-test-cpp-review/serialized_glsl_paths.py LZ4_LIBRARY STOCK_PROTOCOL CANDIDATE_PROTOCOL` on the retained Windows fixtures. Each protocol is the measured arm’s `protocol.json`. Additional candidate protocols from the same build can follow. An MSVC developer prompt can build the decoder in a scratch directory with `cl /nologo /O2 /LD /DLZ4_DLL_EXPORT=1 PATH_TO_SLANG/external/lz4/lib/lz4.c /link /OUT:trial-lz4.dll`. The library is used only by the external verifier.

**Keep the fourth patch opt-in.** On the full Release default suite at eight cores, it helped the complete series finish 18.1% and 18.0% earlier than stock. On the full Debug suite at two cores, the port took 4.0% longer while the coordinator consumed 938 additional CPU-seconds. On the Release CPU CI selection, one scheduled run failed to open the LLVM determinant output and its repeat passed. A change to the default requires explaining the output differences and maintaining the stock failure signal. The independent coordinator remains the implementation and measurement reference for the ports. [Matched-core default suites](../stock-ports-default-core-sweep/README.md) · [Release CI failure and repeat](release-ci-output-recheck/README.md)

A separate Windows diagnostic identified another CPU cost in the four-patch port. The coordinator repeatedly polls the output pipes of external compiler children. On the full four-core Debug CPU CI selection, changing an empty read from yielding to a process-handle wait of up to 1 ms took 806.91 s versus 872.97 s with yielding. The same executable made 69 measured external waits in each run. Empty polls fell from 121,090,521 to 11,075, and calling-thread CPU inside the loop fell from 377.16 s to 0.14 s. The runs matched on all 11,684 case histories, native request sequences, audited executables and 142 normalized recordings, with zero descendants at cleanup. The retained-output comparison between the yield and timed-wait runs classified every difference. In the CPU case `legalize-defuse-no-zero-init.slang.5`, the first four floats checked by the test matched. One unchecked element changed from 95.259010 to 0.000000. The separate comparison against frozen stock left three serialized files unresolved in its original fixture audit. This single measured pair covers a diagnostic change outside the four patches. [External compiler wait controls](../external-process-wait/README.md)

**Leave device-key ordering experimental.** On the pinned upstream tree with the four patches, ordering files by key cut sampled peak GPU memory in both repeats. It supplied no repeatable full-suite speedup on upstream, on the four patches, or with request-level ordering in the independent coordinator. [Upstream and four-patch experiment](../tot-device-order/README.md) · [Independent prototype](../prototype-device-order/README.md)

Upstream subsequently merged Jay Kwak’s device-residency changes in [PR #14847](https://github.com/shader-slang/slang/pull/14847). The merged design combines a narrower native device key, lookup before LRU eviction and an explicit cache release on changes of GPU group. On Jay’s Windows RTX 3090 Debug setup, the sum of peak cached devices across eight servers fell from 45 to 12–13. One ordered run finished 70 s sooner and the other 10 s later. With ordering enabled throughout, increasing from eight to 24 servers reduced mean time from 19m22s to 10m17s. His measurements above eight servers have no ordering-off control. Our fixed-eight Release timings predate that merge, and our ordering trial retained the original cache lifetime. The incremental speed of the four ports on top of the merged policy remains unmeasured. [Jay’s experiment and counter definitions](https://github.com/shader-slang/slang/pull/14847#issuecomment-7393338823)

A rebase has one specific integration point. With patch 4 enabled, `innerMain` enters `SlangTrial::runSuite` and returns before the stock file loop. In the merged runner, the stock file loop collects GPU tests, drains them in device order and appends `-device-group` before invoking render-test. The optional scheduler needs to carry that group to each worker if it claims the merged device-release policy. Comparing the combined policies requires checking group transitions and actual device lifetimes as well as result parity and elapsed time. [Ported entry point](patches/04-optional-stock-scheduler.patch#L3029) · [Merged GPU dispatch](https://github.com/shader-slang/slang/blob/c61b2a1a1bb24ee68ab39b8b3aede3f1da81b8a8/tools/slang-test/slang-test-main.cpp#L7775)

## Apply and exercise the patches

Start from a clean checkout at the pinned stock revision. In PowerShell, set `$patchDirectory` to the absolute path of this review's `patches` directory. Each check must see the previous patch applied.

```powershell
$series = Get-Content -Raw (Join-Path $patchDirectory 'series.json') | ConvertFrom-Json
if ((git rev-parse HEAD) -ne $series.base) { throw 'Wrong starting revision' }
foreach ($entry in $series.series) {
    $patch = Join-Path $patchDirectory $entry.patch
    if ((Get-FileHash $patch -Algorithm SHA256).Hash -ne $entry.sha256) { throw 'Patch digest mismatch' }
    git apply --check $patch
    if ($LASTEXITCODE) { throw "Cannot apply $patch" }
    git apply $patch
    if ($LASTEXITCODE) { throw "Failed to apply $patch" }
}
```

With a configured Slang build, add `-DSLANG_ENABLE_EXPERIMENTAL_TEST_SCHEDULER=ON` to the CMake configure command and build the `slang-test` and `test-server` targets. Supply the compiler and unit-test modules from the same configuration. From the repository root, an enabled build accepts the following selections.

```powershell
& $slangTest -use-test-server -server-count 8
& $slangTest -use-test-server -server-count 8 -blocking-test-server-input
& $slangTest -use-test-server -server-count 8 -dependency-safe-schedule
& $slangTest -use-test-server -server-count 8 -test-schedule-history $historyFile
```

## Focused validation

The portable series was applied to the pinned stock sources. The Release build linked both `slang-test` and `test-server` with the scheduler enabled and disabled. All six selection checks produced the expected result, including rejection of the scheduler switch in the disabled build. Its compile commands list zero scheduler source files when disabled and seven when enabled.

All nine Release unit selections passed across ordinary, blocking-input and scheduled modes. The scheduled stock runner passed 87 injected worker controls with zero discrepancies and zero surviving injected PIDs. Its read-ahead control reported both locked files once, consumed a source edited after its speculative read, and selected both updated directives in the correct order. Nine replay-isolation controls exercised sequential, shared-resource and independent-directory execution. The 17-failure boundary control preserved every stock report across the four modes. [Focused Release checks and portable build results](focused-release.json)

The nine Debug unit selections also passed. With 17 deliberately failing files, all four stock-runner modes preserved the same visible failure histories in Debug. Stock entered its retry loop for all 17 files, and the port issued 17 second-attempt file RPCs. The frozen independent executable issued zero. In Release, both scheduled implementations issued zero, matching stock's decision. A matching console ledger alone cannot detect this difference in work. [Stock retry messages, per-case second-attempt counts and unit controls](file-retry-boundary.json)

## Release CPU output-open failure

The first four-core Release CPU run with history scheduling reported 41 final failures. Stock reported 40. The extra case was `tests/autodiff-dstdlib/determinant.slang (llvm)`. Stock, the matched build, adaptive buffering, blocking input and compatible scheduling all passed this case and produced the same 50-byte output (SHA-256 `956f4d95f611578617e0d67416ddf4a68b19ff13c2cf62bc6ea4e45ef512dcbd`). The history-scheduled run left the output empty.

The coordinator clears the output file before dispatch. The renderer then opens it for writing and retries an `EACCES` error with four delays totaling one second. In the failing run, worker 43476 reported `Permission denied (errno 13)` for that exact path. Request 54 received a valid reply after 1.070 seconds. The CPU variant of the same file started on the same worker after that reply and passed. This rules out overlap between those two requests. The trace does not identify which process held the file. [Stock output preparation](https://github.com/jvepsalainen-nv/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-test/slang-test-main.cpp#L5373) · [Renderer open and retry](https://github.com/jvepsalainen-nv/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/render-test/render-test-main.cpp#L1395)

The `pending-failure` and final `fail` entries represent one native execution. Across the run, 41 cases from 29 file groups entered the pending-retry state, exceeding the Release limit of 16 files. The trace contains zero second-attempt dispatches. The reporter carried the LLVM failure into the final count. The original timing therefore includes a different outcome from stock. [Release retry boundary and native dispatch controls](file-retry-boundary.json)

## Experiment design

The Release source pin is the stock revision above. The Debug Windows SDK uses `d1e043f56df51cbc5b8d574eaf590c74e8326f26` and its matching source fixture. Each pair uses the same compiler, native unit modules, selection options, affinity and normal retry policy. Original stock coordinator and worker binaries supply the reference. All arms use the corrected compiler and native unit module for framed output and replay-directory allocation. This design holds patch 1 fixed when measuring patches 2–4.

The **matched control** is the stock executable rebuilt locally with the original shared reader. It uses the same patched worker in legacy polling mode as the buffer-only arm. The **adaptive buffer** arm changes the reader in the coordinator build. The **blocking input** arm changes only the runtime switch, on the same pair of executables. The optional scheduler uses the same runner and worker binaries. Its compatible-order arm measures scheduling, source reads and process supervision together. Its history-order arm prioritizes costly files and units from a fixed measured history and uses the existing resource-mixing policy when choosing eligible groups. Comparing the matched control with the frozen stock binary captures build and worker differences.

Generated-suite arms use eight physical performance cores and eight servers, with the six modes run in forward and reverse order. Default suite arms use eight cores and eight servers. Local Windows CPU CI selections use four physical cores and four servers, including Release and Debug. CPU CI stock references come from the matched corrected trial. Every timed invocation uses a fresh suite fixture, private SDK and a host-wide experiment lock. The reviewer compares full per-case attempt histories, programs and recording multisets against stock. A stock selection can itself report failed tests and return exit 1.

The file retry boundary also needs a targeted test. Stock uses a threshold of 16 failed files in Release and 100 in Debug. The original independent prototype hard-coded 16. The port shares stock's configuration-dependent constant across both execution paths. Seventeen deliberately failing files distinguish the two policies with a short, deterministic test.

[Reproduce the complete local matrix](reproduction.md) · [Build driver](../../../slang-test-cpp-review/stock_port_build.py) · [Native controls](../../../slang-test-cpp-review/stock_port_controls.py) · [Timed runs](../../../slang-test-cpp-review/stock_port_trial.py) · [Outcome and isolation audit](../../../slang-test-cpp-review/stock_port_review.py)

The two generated-suite repetitions measure the elapsed change as each patch is enabled. The comparison includes each arm’s worker faults and checks the native request sequence between compatible and history order. [Incremental patch timings on the full generated suite](generated-patch-steps.md)

[Full Release CPU CI repeat and determinant output audit](release-ci-output-recheck/README.md)
