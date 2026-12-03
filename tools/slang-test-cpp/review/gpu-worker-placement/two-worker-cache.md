# GPU memory held by an idle test-server

On this Windows RTX 4090, enabling the render-test cache in one worker retained **661.66 MiB of dedicated GPU memory** after its final request. Disabling caching left **0.023 MiB**. These are medians across three runs per condition from the Windows GPU Process Memory counters for that worker PID. The second worker successfully dispatched the same shader on D3D11, D3D12, Vulkan and WGPU in all six runs.

| Round | Cache in worker A | A dedicated MiB at idle | A GPU commit MiB at idle | Whole board MiB with A idle | Whole board MiB after A exits | Successful B probes with A idle / after A exits |
|---|---|---:|---:|---:|---:|---:|
| 1 | On | 661.66 | 929.51 | 2,325.41 | 1,662.91 | 4 / 4 |
| 2 | Off | 0.023 | 0.086 | 1,658.91 | 1,658.91 | 4 / 4 |
| 3 | Off | 0.023 | 0.086 | 1,658.79 | 1,672.60 | 4 / 4 |
| 4 | On | 661.66 | 929.51 | 2,328.66 | 1,668.22 | 4 / 4 |
| 5 | On | 661.65 | 929.50 | 2,326.09 | 1,664.04 | 4 / 4 |
| 6 | Off | 0.023 | 0.086 | 1,656.91 | 1,656.91 | 4 / 4 |

Each round used two fresh, persistent native Release workers with private working directories. Worker B first dispatched the stock `tests/compute/simple.slang` shader uncached on all four APIs to verify adapter support. Worker A ran the same shader once per API at each of two matrix layouts, then remained idle. B repeated its original four requests while A was alive and again after A exited. The intervention was the presence of the native cache flag on **A alone**. Both workers used the frozen corrected test-server and the same stock render-test DLL. There was no renderer instrumentation in these rounds. The NVIDIA driver reported version 610.88.

All **120 shader dispatches** returned success, named the NVIDIA GeForce RTX 4090, and produced the four expected buffer values. Twelve workers exited cleanly and the six Windows Job Objects were empty. The second worker recorded zero device-creation failures in both conditions. This experiment establishes that completed requests can leave substantial GPU memory owned by an idle process. It leaves the reported private driver-pool threshold and the cause of the access violations open. Exiting A releases all of its process resources. NVML reports board-wide memory and Windows reports bytes for individual PIDs. Neither measurement counts the unnamed driver resource.

The archive includes every raw request and response frame, renderer diagnostics, shader output, per-PID and whole-board counters, binary identities and cleanup results. The review script decodes the wire captures independently, reconciles every call by worker and request ID, and checks each backend and output. [Raw evidence](gpu-cache-probe.zip) · [Measured values](cache-probe-comparison.json) · [Experimental rationale](../stock-ports/gpu-device-cache.md)

To reproduce from the review checkout on the trial workstation, use a fresh output directory and the frozen SDK. Set `--adapter` to an identifying substring when running on another adapter. The driver holds the shared workstation experiment mutex.

```powershell
$out = '../output/cpp-runner/gpu-worker-placement/cache-probe-repeat'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
python -B tools/slang-test-cpp-review/gpu_cache_probe.py $out ../output/cpp-runner/rollout-corrections ../slang $harness
python -B tools/slang-test-cpp-review/gpu_cache_probe_report.py $out $harness
```
