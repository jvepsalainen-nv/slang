# Running GPU requests in device-key order

**Grouping by the full device key eliminated two thirds of device creations when the working set exceeded cache capacity.** With a single retained device, grouping twelve real compute requests by their four graphics backends reduced creations from twelve to four. Both runs took under 1.72 seconds grouped and over 3.91 seconds cyclic. With the existing ten-entry cache, four keys already fit. Both orders then created four devices and the direction of the timing difference changed between repeats.

| Retained-device cap | Distinct keys | Order | Dispatches per run | Creates / hits / evictions per run | Peak live entries | Elapsed s, repeat 1 / 2 |
|---:|---:|---|---:|---|---:|---:|
| 1 | 4 | Cyclic | 12 | 12 / 0 / 11 | 1 | 4.205 / 3.918 |
| 1 | 4 | Grouped | 12 | 4 / 8 / 3 | 1 | 1.543 / 1.714 |
| 10 | 4 | Cyclic | 12 | 4 / 8 / 0 | 4 | 1.618 / 1.274 |
| 10 | 4 | Grouped | 12 | 4 / 8 / 0 | 4 | 1.403 / 1.309 |
| 10 | 14 | Cyclic | 42 | 42 / 0 / 32 | 10 | 7.828 / 8.286 |
| 10 | 14 | Grouped | 42 | 14 / 28 / 5 | 10 | 3.066 / 3.208 |

Each key had three independent dispatches from the stock `tests/compute/simple.slang` fixture. Cyclic ordering visited every key before returning to the first. Grouped ordering completed the three requests for one key before advancing. Repeat two reversed both key order and which condition ran first. Every timed invocation used a fresh worker, with the same worker retained for its entire workload. The ported cache trace identified the actual backend, creation, eviction, and reuse of each device ID. One-entry mode matched on the original full key and retained the current device until a different key was requested. Elapsed time spans the first request through the final output check. It includes RPC and shader execution. Job time, including worker startup and shutdown, is recorded separately. [Per-invocation results](key-order-results.json) · [One-entry implementation](active-key-only.patch)

The four-key workload used D3D11, D3D12, Vulkan, and WGPU. The fourteen-key control varied the D3D11 and D3D12 profile, the Vulkan direct versus via-GLSL setting, and row versus column matrix layout. All **264 dispatches** returned success, named the NVIDIA GeForce RTX 4090, and produced the shader's four expected output words. Each dispatch retained the same output filename and native arguments in every matched condition. The per-request response and output comparisons found zero differences. All twelve workers quit cleanly and every process tree was empty. [Workload manifests, framed requests and replies, device events, output files, binary hashes and cleanup records](gpu-key-order.zip)

With four grouped keys, one retained device provided the same eight cache hits as four resident devices on this workload. With fourteen keys, grouping reduced elapsed time by **60.8% and 61.3%** in the two paired reversals. Peak occupancy still reached ten with either ordering under the original policy. Its extra fifth grouped eviction follows from checking capacity before looking up a hit. [Eviction-order analysis](../stock-ports/gpu-device-cache.md)

This supports testing key affinity as a preference among **already eligible** file groups on a stable GPU worker. Real files can request multiple backends. Scheduling and cache ownership must preserve within-file order, output dependencies, crash isolation and retries. The one-worker experiment measures a reuse opportunity. Full-suite timing and the number of GPU-owning servers remain separate questions. [Multi-worker placement trial](README.md) · [Two-worker residency measurements](two-worker-cache.md)

## Reproduction

From the review checkout, build both renderers, then use a fresh `key-order` directory under the same experiment root. The helper verifies the binary identities and acquires the shared workstation mutex for every measured run. `--adapter` accepts a substring of the expected adapter name.

```powershell
$tools = 'tools/slang-test-cpp-review'
$out = '../output/cpp-runner/gpu-worker-placement'
$sdk = '../output/cpp-runner/rollout-corrections'
$helpers = '../slang-rust-trial/tools/slang-test-rs/trial'
python -B "$tools/gpu_placement_build.py" $out $sdk $helpers
python -B "$tools/gpu_placement_build.py" "$out/active-key" $sdk $helpers --active-key
python -B "$tools/gpu_key_order.py" "$out/key-order-repeat" $sdk ../slang $helpers
```
