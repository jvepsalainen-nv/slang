# Reproducing the Windows rollout checks

The measured comparison pairs the authoritative stock executable and stock test-server with the native prototype and its worker. Each side uses a private SDK copy and fresh suite fixture. Within each build configuration both SDKs use identical corrected compiler and native unit DLLs. The corrected compiler owns automatic replay-directory creation. Every program loading the compiler, including stock, needs that DLL to exercise the correction.

Run the published scripts from the C++ review checkout. The paths below use the original workstation's sibling checkout layout. The [saved CPU and T4 trials](../blocking-default/ci/README.md) identify the Debug artifact, SDK and source commits. The [blocking-input matrix](../blocking-default/README.md) identifies the Release SDK, stock binaries and history. The external staging and measurement helpers live in the saved Rust checkout. All new builds, SDK copies and measurements are written to the new output directory. Set up a fresh output directory for each attempt.

```powershell
$out = '../output/cpp-runner/rollout-reproduction'
$helpers = 'tools/slang-test-cpp-review'
$review = 'tools/slang-test-cpp/review'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
Expand-Archive "$review/rollout-corrections/reproduction.zip" $out
python -B "$out/build.py" Debug Release
python -B "$out/stage_products.py"
python -B "$out/run.py"
python -B "$out/pipe_benchmark.py"
python -B "$out/pipe_controls.py"
python -B "$out/supervisor.py"
python -B "$helpers/replay_collision_control.py" ../output/cpp-runner/ci-configurations/debug-sdk/Debug/bin/test-server.exe "$out/Debug/build/Debug/bin/test-server.exe" "$out/debug-replay-collision" $harness --window-ms 3000
python -B "$out/review.py"
```

The [binary manifests and build logs](build-provenance.zip) identify the original machine-specific inputs. Building and staging regenerate the manifests for the new path. Run the scripts sequentially. The same named workstation mutex guards timed suites, control programs and staging.

The pipe probe links the same Release core library into both consumers and substitutes the revised buffered-stream object in one. Its writer sends two frames in one synchronous write. Each consumer verifies frame lengths and payload hashes. The retained-byte counter sums live buffered bytes at capacity changes. It excludes allocator metadata and any copies elsewhere in the process. A separate control splits a frame header and payload at several offsets and checks truncated bodies, truncated headers and empty input.

The saved headroom analysis uses Job Object CPU accounting and the coordinator's monotonic admission and completion events. Extract an arm archive first, then pass the directory containing its protocol, events and run files. Generating the PNG requires ReportLab, PDFium's Python bindings and Pillow.

```powershell
python -B "$helpers/schedule_headroom.py" "$out/headroom.json" "$out/arms/debug-nogpu-4c-4s-prototype/primary"
python -B "$helpers/headroom_report.py" "$out/headroom-review" "$out/headroom.json" --cohort "Local corrected Windows Debug CPU selection" --chart-arms debug-nogpu-4c-4s-prototype
```
