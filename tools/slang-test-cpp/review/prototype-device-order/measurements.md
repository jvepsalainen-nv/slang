# Device-key ordering in the independent C++ coordinator

Windows Release default suite on eight physical performance cores with eight test servers. Each server retains its ten-entry device cache. Normal, File, FIFO and Key use the same binary and telemetry. The current prototype brackets those runs with its original executable.

| Mode | Repeat | Elapsed s | Mean cores | Peak tree commit GiB | Graphics creations | Peak cached graphics devices | Sampled peak adapter VRAM GiB | Mean sampled GPU busy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Current prototype | 1 | 374.97 | 6.14 | 35.02 | 359 | 69 | 22.41 | 18.7% |
| Current prototype | 2 | 380.49 | 6.13 | 37.27 | 346 | 71 | 19.95 | 18.8% |
| normal | 1 | 378.51 | 6.10 | 34.24 | 335 | 68 | 19.13 | 18.4% |
| normal | 2 | 377.61 | 6.15 | 33.41 | 354 | 70 | 19.32 | 18.0% |
| file | 1 | 374.98 | 6.14 | 33.55 | 339 | 68 | 15.26 | 18.4% |
| file | 2 | 382.84 | 6.07 | 32.94 | 356 | 69 | 17.97 | 17.7% |
| fifo | 1 | 375.85 | 6.12 | 33.61 | 357 | 70 | 19.11 | 19.2% |
| fifo | 2 | 377.07 | 6.10 | 34.90 | 331 | 70 | 19.01 | 17.7% |
| key | 1 | 376.78 | 6.11 | 32.60 | 356 | 70 | 18.34 | 18.7% |
| key | 2 | 379.47 | 6.06 | 36.00 | 352 | 69 | 22.15 | 17.2% |

| Comparison | Mean control s | Mean treatment s | Change in mean elapsed | Case histories changed (R1/R2) | Shader outputs changed (R1/R2) |
|---|---:|---:|---:|---:|---:|
| current → normal | 377.73 | 378.06 | +0.09% | 0/0 | 0/0 |
| normal → file | 378.06 | 378.91 | +0.23% | 0/0 | 0/0 |
| normal → fifo | 378.06 | 376.46 | -0.42% | 0/0 | 0/0 |
| fifo → key | 376.46 | 378.13 | +0.44% | 0/0 | 0/0 |
| normal → key | 378.06 | 378.13 | +0.02% | 0/0 | 0/0 |
| current → key | 377.73 | 378.13 | +0.11% | 0/0 | 0/0 |

| Pair | Repeat | Native method changes | Shader outputs checked | Eligible argument multiset matched | Matched / left / right replay sessions | Non-equivalent native executables |
|---|---:|---:|---:|---|---:|---:|
| normal → file | 1 | 0 | 7,409 / 7,409 | yes | 142 / 142 / 142 | 0 |
| normal → file | 2 | 0 | 7,409 / 7,409 | yes | 142 / 142 / 142 | 0 |
| fifo → key | 1 | 0 | 7,409 / 7,409 | yes | 142 / 142 / 142 | 0 |
| fifo → key | 2 | 0 | 7,409 / 7,409 | yes | 142 / 142 / 142 | 0 |
| normal → key | 1 | 0 | 7,409 / 7,409 | yes | 142 / 142 / 142 | 0 |
| normal → key | 2 | 0 | 7,409 / 7,409 | yes | 142 / 142 / 142 | 0 |

| Mode | Repeat | Eligible requests | Confirmed native keys | Worker migrations | Cross-file pairs overtaken in the queue | Pairs also reversed at pipe write | Same key as previous acknowledged request |
|---|---:|---:|---:|---:|---:|---:|---:|
| normal | 1 | 4597 | 4597 | 0 | 0 | 0 | 2 |
| normal | 2 | 4597 | 4597 | 0 | 0 | 0 | 3 |
| file | 1 | 4597 | 4597 | 0 | 0 | 0 | 10 |
| file | 2 | 4597 | 4597 | 0 | 0 | 0 | 8 |
| fifo | 1 | 4597 | 4597 | 367 | 0 | 0 | 211 |
| fifo | 2 | 4597 | 4597 | 355 | 0 | 0 | 201 |
| key | 1 | 4597 | 4597 | 419 | 110 | 67 | 215 |
| key | 2 | 4597 | 4597 | 470 | 131 | 86 | 248 |

One request could pass two older requests. Counting distinct requests that actually started their pipe write ahead of at least one overtaken request gives **66 of 4,597 (1.44%)** in the first key-ordered run and **84 of 4,597 (1.83%)** in the second. To reproduce these counts, join each `request_pick.ticket` and each ticket in its `overtaken` list to the first nonzero `write_start_ns` reported for that ticket on `ack` or `worker_fault`. Keep pairs where the picked ticket started first, then count distinct picked tickets. [First run events](r1-key.zip) · [Second run events](r2-key.zip)

The median time from a render request becoming ready to receiving a worker was 4.65 ms with FIFO and 4.69 ms with key preference in the first pair, then 4.60 ms and 4.48 ms in the second. The 95th percentiles were all between 14.12 ms and 14.27 ms. The two repeats show little change in queue delay under the same eight-worker limit. [Per-run queue measurements](results.json)

Normal uses the existing history scheduler. File sorts eligible file positions by their calibrated key sequences. FIFO and key both lease workers for eligible individual render calls. Comparing these two modes measures the incremental effect of key preference. Adapter memory samples include other processes using the GPU.

[Results and workload checks](results.json) · [Frozen trial inputs](inputs.zip)
