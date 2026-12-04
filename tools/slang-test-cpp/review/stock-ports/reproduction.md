# Reproduce the stock port comparison

Use the [corrected CI SDK and source staging recipe](../rollout-corrections/reproduction.md) first. It pins the native compiler, worker, unit modules and histories for each configuration. Use the same sibling checkout layout, an empty output directory, and the same Windows toolchain. The build logs include all CMake arguments. The Python helpers are external to the executable.

The plotting commands below require ReportLab, Pillow and pypdfium2. The review scripts import successfully with Python 3.12.14, ReportLab 4.4.9, Pillow 13.0.0 and pypdfium2 5.13.0. Use that environment for the chart command if the trial harness uses a different interpreter.

```powershell
$review = 'tools/slang-test-cpp/review'
$helpers = 'tools/slang-test-cpp-review'
$corrected = '../output/cpp-runner/rollout-corrections'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
$out = '../output/cpp-runner/stock-ports-reproduction'
python -B "$helpers/export_stock_ports.py" "$out/patches"
if ($LASTEXITCODE) { throw 'Patch export failed' }
python -B "$helpers/stock_port_build.py" $out $corrected $harness
if ($LASTEXITCODE) { throw 'Build failed' }
python -B "$helpers/stock_port_patch_control.py" ../slang "$out/patches" $out $corrected "$out/patch-control" $harness
if ($LASTEXITCODE) { throw 'Patched stock build control failed' }
foreach ($config in 'Release','Debug') {
    python -B "$helpers/stock_port_controls.py" $out $corrected $harness --cfg $config
    if ($LASTEXITCODE) { throw "$config controls failed" }
}
python -B "$helpers/stock_port_retry_control.py" $out $corrected $harness
if ($LASTEXITCODE) { throw 'Frozen retry-boundary control failed' }
function Invoke-PortSelection($config, $suite, $rep, $modes) {
    python -B "$helpers/stock_port_trial.py" $out $corrected $harness --cfg $config --suite $suite --rep $rep --modes @modes
    if ($LASTEXITCODE) { throw "$config $suite repetition $rep failed to finish" }
}
Invoke-PortSelection Release generated 1 @('stock','control','buffer','blocking','compatible','scheduled')
Invoke-PortSelection Release generated 2 @('scheduled','compatible','blocking','buffer','control','stock')
python -B "$helpers/generated_port_steps.py" $out $corrected "$out/generated-step-review" $harness
if ($LASTEXITCODE) { throw 'Generated-suite patch comparison failed' }
Invoke-PortSelection Release cpu 1 @('blocking','buffer','compatible','scheduled','control')
Invoke-PortSelection Debug cpu 1 @('blocking','scheduled')
Invoke-PortSelection Release default 1 @('stock','blocking','scheduled')
python -B "$helpers/stock_port_review.py" $out $corrected "$out/review" "$review/rollout-corrections" $harness
if ($LASTEXITCODE) { throw 'Outcome audit failed' }
python -B "$helpers/stock_port_plot.py" $out $corrected "$out/review"
```

The timing and build helpers acquire the same workstation-wide named mutex as the other runner experiments. Completed arms are identifiable by their summaries. An incomplete timed arm retains its raw data for inspection. Each subprocess's console status is recorded, including an expected nonzero status on suites where stock has failing cases. The chart helper uses ReportLab, PDFium's Python bindings and Pillow. Use the measured baseline's freshly staged SDK, fixtures and case logs when regenerating comparisons.

The control executable changes only the coordinator's shared read-buffer implementation between the two local builds. Both run the same patched server. To reproduce the two independent compiler and native unit changes, the [framing and replay controls](../rollout-corrections/README.md) use the normal production API paths and check the raw worker pipe. The stock port's additional controls use the real stock executable with scheduling either disabled or enabled at build and run time.

The experiment driver passes the private SDK path and selected test settings directly to each child's process environment. The first generated stock and default eight-core stock arms completed with the original harness. Its following two arm preparations stopped in Git before any runner launch because restoring the parent environment discarded an inherited empty config value on Windows. The driver resumed those two arms with child-only environments. Both completed stock measurements retain their original raw evidence.
