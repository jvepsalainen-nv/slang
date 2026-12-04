# Full-suite trial of Yong He’s device-key ordering

**Decision. Keep the four-patch runner’s existing default order.** On this workstation device-key ordering slightly reduced pressure on the patched runner, but provided no repeatable full-suite speedup. On upstream it increased successful graphics-device creations in both repeats. [All timings, peaks and output checks](measurements.md)

This trial used the December 3 upstream pin and preserved the native cache lifetime. The December 4 upstream merge also changes the cache key and releases devices when a worker changes group. Its eight-server comparison measured the sum of per-server cache peaks. The table below counts simultaneously retained cached devices from lifecycle timestamps. The two measurements use different definitions. [Merged upstream policy and measurements](https://github.com/shader-slang/slang/pull/14847#issuecomment-7393338823)

Our saved traces also permit the same aggregation by summing each worker’s peak cached graphics entries. Eight worker lifetimes held graphics entries in every scored run. Using that sum, whole-file ordering changed upstream’s peaks from **79 to 76** and **77 to 76**. With the four patches the changes were **75 to 75** and **76 to 73**. Each individual worker still reached nine or ten entries. This rules out the peak-aggregation convention as the main explanation for the difference from Jay’s results. His cache policy, workload, build and hardware also differed. To reproduce these sums, add `peak_graphics` over `order_proof.workers` for each run. [Worker-level peak measurements](results.json)

| Runner | Normal mean | Ordered mean | Graphics devices created, normal → ordered | Peak cached devices, normal → ordered |
|---|---:|---:|---|---|
| Upstream | 455.41 s | 454.08 s | 333 → 354 and 343 → 346 | 68 → 69 and 70 → 68 |
| Upstream + four patches | 370.56 s | 372.52 s | 347 → 339 and 341 → 332 | 70 → 69 and 69 → 68 |

The patched runner saved 8–9 creations and one peak cached object in each repeat. Peak adapter VRAM also fell from 19.57 to 16.21 GiB and from 18.69 to 15.87 GiB. Adapter-wide memory is sampled, and this trial has no counter for the private driver resource on Yong’s machine. Native cache misses that returned an error all reported `SLANG_E_NOT_AVAILABLE`. The two patched pairs recorded 69 → 72 and 62 → 75 such failures across all backend types. Each scored process tree exited with zero survivors.

Across the whole suite, ordering increased the mean number of cached graphics-device entries on upstream from 59.32 to 61.93 in the first pair and from 59.86 to 61.35 in the second. With the four patches, the mean changed from 40.88 to 41.61 and from 41.33 to 40.82. Ordering therefore reduced the patched runner's peak by one entry in each repeat while its mean moved in opposite directions. The mean is the sum of the time each graphics entry spent in a worker cache divided by the full suite's wall time. Every traced cache emptied. The cache counts use the recorded creation, eviction and clear times. Driver-private allocations have no counter here. [Device-seconds, exact mean residency and input archive hashes](residency-duration.json) · [Lifecycle analysis](../../../slang-test-cpp-review/tot_device_order.py) · [Per-arm cache traces](measurements.md)

Ordering changed what workers executed. All 1,033 eligible files moved and actually ran. With patches, the share of consecutive eligible file starts on the same thread that had identical key sequences rose from about 68% to 95% in both repeats. A file can switch APIs internally, and each server retains its own ten-entry cache. Better file adjacency yielded only 2.5% fewer successful graphics creations across the full workload. The four-patch runner in its normal order already finished 18.6% sooner than traced upstream in this experiment. [Worker execution counts and full traces](results.json)

The calibration explains why matching file sequences produced little change in the CPU chart. Of the 1,033 eligible files, 974 used multiple distinct graphics keys. The most common sequence, measured on 798 files, visits WGPU, D3D11, D3D12 and two Vulkan configurations. The two Vulkan keys differ in their target flags. Adjacent files with that sequence still cycle through five keys on each worker. In repeat 1 the patched runner recorded 7,845 successful graphics cache hits in each order. Successful creations fell from 347 to 339, and whole-tree CPU use averaged 6.13 and 6.06 cores respectively. The trial counted creations but did not time their individual contribution to the critical path. [Per-file key sequences](inputs.zip) · [Per-arm cache counts and mean CPU](results.json)

All 21,887 case histories, including retries, matched pristine upstream in every scored run. Each run reported 20,651 passed, 1,003 ignored and 233 failed. All 7,409 retained eligible shader outputs matched byte-for-byte, and all 17 captured executables passed the existing equivalence check. Both patched pairs matched on native method and retry sequences and all 142 normalized replay sessions. Upstream produced 117–119 replay sessions across its scored runs, and the normalized recordings differed both within ordered/normal pairs and across ordinary controls. Full replay parity is established only within the patched pairs. [Case and recording comparisons](results.json)

[CPU and worker utilization, repeat 1](utilization-r1.png) · [CPU and worker utilization, repeat 2](utilization-r2.png)

## Experiment

This trial measures how much grouping independent GPU test files by their render-device keys adds to each of two runners. The upstream control uses shader-slang/slang commit `f09b2bbfeff510b91e174abf012431b7acc32970`, the head of upstream master when the experiment was pinned on 3 December 2026. The patched runner applies the four reviewed changes to that same revision. They cover framed diagnostics and replay corrections, buffered pipe growth, blocking worker input, and the optional scheduler with its existing frozen history. [Upstream source](https://github.com/shader-slang/slang/tree/f09b2bbfeff510b91e174abf012431b7acc32970) · [Four portable patches](../stock-ports/patches/series.json)

Each timed invocation runs the complete Windows x64 Release default suite with eight test servers on the same eight physical performance cores of an Intel Core Ultra 9 285K. The measured adapter is an NVIDIA GeForce RTX 4090. The tree runs in a Windows Job Object. Each arm gets a fresh source fixture and private SDK. A workstation-wide experiment mutex serializes builds, timing and analysis. Cache capacity is ten entries per test-server. GPU-worker placement follows each runner’s normal policy.

| Runner | Normal order | Device-key order |
|---|---|---|
| Upstream | Native file order | Sort eligible files within their existing slots |
| Upstream with four patches | History-based scheduler | Apply the same key ordering after history sorting |

A separate pristine upstream run provides the reference for case outcomes. A second unscored run records the actual graphics keys used by each file. Both ordered arms reuse that frozen manifest. Normal and ordered timings use the same binaries and tracing within each runner. The eight trials run in forward and reverse order, with two measurements per cell. The calibration cost is reported separately. Keeping a manifest current as tests or GPU capabilities change is an additional adoption cost. [Ordering algorithm, eligibility and trace formats](ordering.md)

The report compares native case histories and final verdicts, recordings, executable outputs, eligible shader outputs, process-tree cleanup, worker dispatch and graphics cache lifecycle. Peak residency means simultaneously retained graphics-device cache entries across the observed direct workers. Adapter-wide VRAM is sampled separately. No public counter on this machine identifies the private driver resource Yong observed. [Earlier controlled ordering and placement experiments](../gpu-worker-placement/README.md)

## Reproduction on the Windows trial workstation

From the C++ review checkout, choose a fresh evidence directory. The build seeds its external Git object stores from an initialized neighboring `../slang` checkout, fetches missing pinned revisions, and verifies each gitlink. Staging and workstation serialization use the trial harness in the neighboring Rust checkout. The original frozen scheduler history is included in `inputs.zip` as `history.json`; set `$history` to that file when reproducing outside the original evidence tree. [Source revisions, history and SDK hashes](inputs.zip)

Use a Python environment containing ReportLab, Pillow and pypdfium2 to reproduce the utilization figures.

```powershell
$evidence = '../output/cpp-runner/tot-key-fullsdk-f09b2bb'
$harness = '../slang-rust-trial/tools/slang-test-rs/trial'
$history = '../output/cpp-runner/production-trial/v3/resources-default-8/history.json'
python -B tools/slang-test-cpp-review/tot_key_trial.py $evidence $harness $history
```

An initial diagnostic fixture contained only the SDK binary directory. Seventeen linker errors reported a missing `slang-rt.lib`. All scored runs and their pristine reference use the complete Release `bin`, `include` and `lib` directories, with hashes verified before launch. The diagnostic timing is excluded.

The trial writes each invocation and binary identity into the evidence directory. The reviewer regenerates the comparisons and portable archives from these files and the retained fixtures.

```powershell
python -B tools/slang-test-cpp-review/tot_key_review.py $evidence tools/slang-test-cpp/review/tot-device-order $harness
```
