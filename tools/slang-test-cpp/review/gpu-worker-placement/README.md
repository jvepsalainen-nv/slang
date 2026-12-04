# Does concentrating GPU work in a few Slang test servers help on Windows?

**Grouping requests by device key saved time when the keys exceeded cache capacity. Fixing GPU work to two servers reduced peak residency at both server counts.** On this Windows RTX 4090, the runtime effect of fixed placement depended on the number of servers. These measurements used the Release build.

| Comparison | Graphics device creations per run | Peak live graphics cache entries | Wall time |
|---|---:|---:|---|
| Key order, cyclic → grouped, 14 keys and 10 entries | 42 → 14 | 10 → 10 | 7.83 → 3.07 s and 8.29 → 3.21 s |
| Key order, cyclic → grouped, 4 keys and 1 entry | 12 → 4 | 1 → 1 | 4.21 → 1.54 s and 3.92 → 1.71 s |
| Floating → fixed GPU owners, 8 servers on 8 cores | 83–95 → 56–59 | 62 → 18 | 57.87 → 59.32 s, two-run mean |
| Floating → fixed GPU owners, 16 servers on the same 8 cores | 120–122 → 66–70 | 108–109 → 18 | 65.87 → 54.23 s, two-run mean |

With four keys and ten cache entries, both orders made four devices and neither order won both timings. Across the two placement settings, fixed owners kept peak sampled adapter VRAM between 4.47 and 4.89 GiB. Floating permits peaked at 9.21–9.56 GiB with eight servers and 13.86–14.53 GiB with sixteen.

With the same two GPU permits, fixed ownership also reduced the average number of live cached graphics devices throughout the compute-and-diagnostics selection. At eight servers, the floating and fixed means were 46.90 and 12.61 in repeat one, then 46.45 and 12.44 in repeat two. At sixteen servers, they were 75.03 and 14.32, then 76.05 and 13.26. To reproduce, add the interval from each successful graphics cache insertion to its eviction or clear, across all worker traces, and divide by parent wall time. Every cache emptied. Full-suite device-key ordering produced a much smaller change in this metric in its separate experiment. [Eight-server floating trace](8s-r1-floating.zip) · [Eight-server fixed trace](8s-r1-fixed.zip) · [Sixteen-server floating trace](16s-r1-floating.zip) · [Sixteen-server fixed trace](16s-r1-fixed.zip) · [Full-suite ordering on upstream and the four patches](../tot-device-order/README.md)

For CI, keep two fixed owners as an opt-in way to bound memory. The unrestricted port completed the same compute and diagnostics selection in about half the time of either two-permit configuration on this machine. The key-order timings cover controlled render requests. The two-worker probe confirmed idle GPU memory residency and completed every second-worker render successfully. The reported driver failure threshold remains unknown. [Device-key ordering](key-order.md) · [Placement timings, case comparisons and cache traces](measurements.md) · [Two-worker memory probe](two-worker-cache.md) · [Evidence verification](verification.json)

Subsequent full-suite trials found no repeatable speedup from ordering eligible files on upstream, on the four-patch port, or on the independent prototype. In the independent prototype the key-based choice among ready individual requests also took 0.44% longer on average than FIFO with the same worker selection. These trials used eight servers on eight physical cores and retained the ten-entry cache. [Upstream and stock-port results](../tot-device-order/README.md) · [Independent prototype results](../prototype-device-order/README.md)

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
if ($LASTEXITCODE) { throw 'One-entry renderer build failed' }
python -B "$tools/gpu_key_order.py" "$out/key-order" $corrected ../slang $helpers
if ($LASTEXITCODE) { throw 'Device-key ordering experiment failed' }
python -B "$tools/gpu_placement_review.py" $out "$out/review" $helpers
```

[Experimental native source delta](placement-and-telemetry.patch) · [Frozen stock patches](../stock-ports/README.md) · [Separate default-suite 1–16 core sweep](../stock-ports-default-core-sweep/README.md)
