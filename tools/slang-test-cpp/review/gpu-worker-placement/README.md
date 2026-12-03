# Does concentrating GPU work in a few Slang test servers help on Windows?

The [source investigation](../stock-ports/gpu-device-cache.md) found that a server retains render-test devices after a request finishes. A coordinator can limit concurrent GPU groups to two while allowing every worker to retain a cache. This experiment separates the effect of limiting concurrency from the effect of keeping GPU work on the same workers.

## Scheduling experiment

The Release workload combines the stock `tests/compute/` and `tests/diagnostics/` selections, including normal native retries. Both selections use the same staged source as the default-suite comparison. The first supplies multi-API graphics work and the second supplies predominantly CPU work. Each configuration runs on eight distinct performance cores with either eight or sixteen servers. Windows Job Objects enforce the affinity for the full process tree. All fixtures and SDKs are private to a run.

| Mode | Concurrent GPU groups | Which workers can receive a GPU group? |
|---|---:|---|
| Stock reference | Stock behavior | Stock dispatch with the frozen renderer |
| Stock with cache telemetry | Stock behavior | Stock dispatch with the instrumented renderer |
| Unrestricted port | Server count | All slots |
| Floating permits | 2 | All slots |
| Fixed owners | 2 | Slots 0 and 1 |

The three port modes run the **same executable, renderer, native worker, frozen cost history and output reservation logic**. Fixed owners change only eligibility for a group that the existing scheduler classifies as using a device. CPU work remains eligible for all slots. A file and its API variants stay together. The experiment preserves the full cache key, original eviction order and cache size. It does not add a per-key sort. Fresh runs in forward and reverse order give two observations per instrumented mode at each server count. Each count also has a fresh reference with the unmodified stock renderer. The reference checks whether instrumentation or the local renderer build changed the selected cases or verdicts.

The primary comparison is fixed owners versus floating permits at the same cap. The unrestricted port measures the separate effect of lowering concurrent GPU groups. The native cache trace records each successful creation, hit, eviction, failed creation and explicit clear, with monotonic time and process identity. It leaves JSON-RPC stdout available for framed replies. A peak in this trace counts retained D3D11, D3D12, Vulkan, Metal or WGPU cache entries. Uncached CUDA devices and driver-internal contexts are outside that count. Adapter VRAM and worker process-tree commit are measured separately. A device-cache benefit requires an observed reduction in residency or creation churn. A scheduling speed benefit also requires comparable case histories, native work and clean process supervision.

## Two-worker cache probe

Two fresh workers use real framed RPCs and the corrected Release SDK. In six interleaved conditions only worker A's caching setting varies. A stays idle after rendering. Worker B runs the same uncached D3D11, D3D12, Vulkan and WGPU probes before warm-up, while A is idle, and after A exits. Each successful dispatch must return the expected output. Worker memory, GPU telemetry, adapter and process identity, wire responses and cleanup are retained. The private resource units reported on Yong's machine have no identified counter on this workstation.

## Direct test of device-key ordering

The direct comparison sends the same independent render requests to a persistent worker in cyclic or key-grouped order, with fresh workers and reversed run order on the second pass. One renderer retains a single active full device key. An exact-key hit reuses the device and its debug bridge. A genuine miss releases the old device before creating the next one. The ten-entry policy supplies a control. The experiment counts observed device creations, evictions, hits and retained entries, and checks each adapter and output. This isolates what ordering can achieve when the input keys are known. Applying it to general Slang test files also needs a way to predict keys for multi-API groups and respect the dependencies across cases. [One-entry companion source delta](active-key-only.patch)

## Reproduce locally

From the review checkout, after staging the corrected SDK and default-sweep inputs, run the following PowerShell commands. The helper directory supplies the same Windows experiment mutex and source staging used by the default sweep.

```powershell
$tools = 'tools/slang-test-cpp-review'
$out = '../output/cpp-runner/gpu-worker-placement-reproduction'
$corrected = '../output/cpp-runner/rollout-corrections'
$full = '../output/cpp-runner/stock-ports-default-core-sweep'
$helpers = '../slang-rust-trial/tools/slang-test-rs/trial'
python -B "$tools/gpu_placement_build.py" $out $corrected $helpers
if ($LASTEXITCODE) { throw 'Placement experiment build failed' }
python -B "$tools/gpu_worker_placement.py" $out $corrected $full $helpers
if ($LASTEXITCODE) { throw 'Placement comparison failed' }
python -B "$tools/gpu_cache_probe.py" "$out/cache-probe" $corrected ../slang $helpers
if ($LASTEXITCODE) { throw 'Two-worker cache probe failed' }
python -B "$tools/gpu_placement_build.py" "$out/active-key" $corrected $helpers --active-key
```

[Experimental native source delta](placement-and-telemetry.patch) · [Frozen stock patches](../stock-ports/README.md) · [Separate default-suite 1–16 core sweep](../stock-ports-default-core-sweep/README.md)
