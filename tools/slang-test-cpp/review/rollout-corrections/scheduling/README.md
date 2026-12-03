# Scheduling headroom on the Windows workstation

Saved blocking-input prototype before the output and replay corrections. Full-suite sweeps use repetition one at each cap. The CI selections use their saved single local run per configuration.

The clock runs from coordinator launch to parent exit. Worker occupancy counts admitted groups until group completion. Native calls are counted from dispatch through reply acknowledgement or fault. A call includes pipe I/O, native execution and result verification. Process-tree CPU includes the coordinator, test-servers and their descendants. An assigned group can be executing, waiting on a reply or waiting for a child or device. CPU use alone cannot distinguish those waits.

## Scaling from one physical core

The linear reference is the measured one-core, one-server wall time divided by eight. It assumes all work scales evenly and parallel execution incurs zero overhead. The eight-core observation is the preselected first pair. It can miss that reference even when the dispatcher continually has work assigned.

| Suite | One core s | Linear reference at eight s | Eight cores s | Speedup | Parallel efficiency | Extra tree CPU vs one core, s |
|---|---:|---:|---:|---:|---:|---:|
| Default | 2131.34 | 266.42 | 344.39 | 6.19× | 77.4% | 278.05 |
| Generated | 325.92 | 40.74 | 54.53 | 5.98× | 74.7% | 67.94 |

Across the matched 1/2/4/8/16-core sweep, the case-history and native request-sequence audits recorded 0 differences from the corresponding one-core run. CPU time measures time scheduled on a processor, including kernel execution. Clock frequencies and contention can change with core count. The 16-core configuration adds eight efficiency cores. [All strong-scaling points and checks](strong-scaling.json)

## Eight physical cores and eight servers

Each summary uses five complete runs of that suite. The headroom is actual wall time minus the larger of the measured CPU-work and phase resource floors, computed per repetition. The percentage in the last column allocates unused core-seconds according to worker state.

| Suite | Median wall s | Mean assigned slots, median | Mean outstanding native calls, median | Mean cores, median | Maximum scheduling gain, median s | Gain ceiling across runs | Unused CPU with every slot assigned, median |
|---|---:|---:|---:|---:|---:|---:|---:|
| Default | 347.35 | 7.89 | 7.12 | 6.39 | 4.76 | 1.2–1.6% | 93.4% |
| Generated | 54.37 | 7.70 | 7.39 | 6.46 | 1.97 | 3.3–5.8% | 79.8% |

[Per-repetition observations and bounds](eight-core-repeats.json)

## Server sweeps and CI selections

| Suite | Cores | Servers | Wall s | Mean assigned slots | Mean outstanding native calls | Mean cores | All slots assigned, % of wall | ≥95% CPU, % of wall | CPU work / cores, s | Phase resource floor, s | Maximum saving at fixed costs, s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Debug CPU CI | 4 | 4 | 845.83 | 3.92 | 3.19 | 3.84 | 96.9 | 86.3 | 811.82 | 829.52 | 16.31 |
| Debug CPU CI | 4 | 8 | 943.77 | 7.56 | 6.26 | 3.88 | 89.0 | 92.2 | 916.37 | 893.65 | 27.41 |
| Default | 8 | 1 | 1933.13 | 1.00 | 0.92 | 1.00 | 99.6 | 0.0 | 241.46 | 1925.42 | 7.71 |
| Default | 8 | 2 | 1039.39 | 1.99 | 1.85 | 1.96 | 99.5 | 0.0 | 254.02 | 1034.89 | 4.50 |
| Default | 8 | 4 | 576.37 | 3.97 | 3.67 | 3.74 | 99.2 | 0.0 | 269.46 | 572.47 | 3.90 |
| Default | 8 | 8 | 344.39 | 7.90 | 7.18 | 6.41 | 98.3 | 20.3 | 275.87 | 340.33 | 4.06 |
| Default | 8 | 16 | 448.14 | 13.71 | 12.89 | 6.62 | 66.8 | 21.2 | 370.56 | 387.68 | 60.47 |
| Generated | 8 | 1 | 309.00 | 0.97 | 0.95 | 1.07 | 97.4 | 0.0 | 41.52 | 300.83 | 8.16 |
| Generated | 8 | 2 | 160.38 | 1.96 | 1.90 | 2.16 | 97.1 | 0.0 | 43.37 | 157.00 | 3.38 |
| Generated | 8 | 4 | 87.38 | 3.91 | 3.78 | 4.21 | 96.4 | 0.0 | 45.96 | 85.35 | 2.03 |
| Generated | 8 | 8 | 54.53 | 7.53 | 7.24 | 6.43 | 90.3 | 18.3 | 43.81 | 51.39 | 3.14 |
| Generated | 8 | 16 | 55.73 | 13.67 | 13.29 | 6.51 | 80.3 | 17.9 | 45.35 | 52.15 | 3.58 |
| Release CPU CI | 4 | 4 | 197.81 | 3.89 | 2.47 | 3.45 | 96.5 | 43.0 | 170.41 | 192.53 | 5.28 |
| Release CPU CI | 4 | 8 | 195.79 | 6.99 | 4.69 | 3.51 | 79.3 | 53.6 | 171.76 | 173.75 | 22.04 |
| Release GPU CI selection | 8 | 8 | 183.55 | 7.35 | 7.22 | 5.01 | 91.1 | 0.0 | 114.87 | 174.81 | 8.74 |

## Where unused core-seconds fell

Windows Job Object CPU counters are sampled at about 250 ms. Each interval's CPU is apportioned uniformly over the overlapping admission states. Columns sum to allocated core-seconds minus measured CPU, within rounding. Signed estimates retain counter quantization. The empty-queue column includes discovery, transitions, serial retries and shutdown. Early discovery can change that column. Eligibility uses the queue, output reservations and device permits observed at that instant.

| Suite | Servers | All slots assigned | Free slot, eligible group | Free slot, blocked queue | Free slot, empty queue | Total unused core-s |
|---|---:|---:|---:|---:|---:|---:|
| Debug CPU CI | 4 | 87.14 | 0.15 | 0.00 | 48.74 | 136.03 |
| Debug CPU CI | 8 | 43.39 | 0.18 | 0.00 | 66.05 | 109.62 |
| Default | 1 | 13474.10 | 0.73 | 0.00 | 58.51 | 13533.34 |
| Default | 2 | 6243.24 | 0.65 | 0.00 | 39.14 | 6283.03 |
| Default | 4 | 2422.45 | 0.51 | 0.00 | 32.29 | 2455.25 |
| Default | 8 | 517.90 | 0.29 | 0.00 | 30.01 | 548.20 |
| Default | 16 | 460.17 | 0.43 | 0.00 | 160.06 | 620.66 |
| Generated | 1 | 2078.22 | 0.80 | 0.00 | 60.80 | 2139.82 |
| Generated | 2 | 904.83 | 0.48 | 0.00 | 30.77 | 936.08 |
| Generated | 4 | 313.60 | 0.42 | 0.00 | 17.32 | 331.34 |
| Generated | 8 | 59.11 | 0.19 | 0.00 | 26.47 | 85.77 |
| Generated | 16 | 37.23 | 0.21 | 0.00 | 45.65 | 83.09 |
| Release CPU CI | 4 | 88.21 | 0.09 | 0.00 | 21.29 | 109.58 |
| Release CPU CI | 8 | 37.81 | 0.19 | 0.00 | 58.10 | 96.10 |
| Release GPU CI selection | 8 | 441.29 | 0.50 | 0.00 | 107.70 | 549.48 |

## What reordering alone could save in the initial file phase

The resource floor holds measured group durations fixed and allows every group to be ready at the start. It takes the maximum of total service divided by slots, longest group, device service divided by permits, and total service holding each exclusive path. The whole-run phase floor above sums the floors of the sequential file and native-unit phases. The separate CPU floor assumes the same CPU work. Both floors can overlap, so their maximum is the tighter joint bound. Neither proves an attainable runtime. The measured-release floor also respects each observed enqueue time. The feasible replay uses longest-ready-first ordering at those enqueue times, which themselves depend on the bounded queue. Contention or faster native execution can change group costs and total CPU work.

| Suite | Servers | Observed s | Resource floor s | Max saving with earlier discovery s | Max saving at measured releases s | Feasible replay s |
|---|---:|---:|---:|---:|---:|---:|
| Debug CPU CI | 4 | 734.71 | 728.58 | 6.13 | 0.00 | 734.71 |
| Debug CPU CI | 8 | 806.48 | 761.73 | 44.75 | 0.00 | 806.48 |
| Default | 1 | 1795.73 | 1791.57 | 4.16 | 0.00 | 1795.73 |
| Default | 2 | 963.27 | 961.29 | 1.98 | 0.00 | 963.27 |
| Default | 4 | 536.32 | 535.13 | 1.19 | 0.00 | 536.31 |
| Default | 8 | 319.92 | 318.10 | 1.82 | 0.00 | 319.92 |
| Default | 16 | 419.87 | 364.06 | 55.81 | 0.00 | 419.87 |
| Generated | 1 | 163.40 | 156.92 | 6.48 | 0.00 | 163.40 |
| Generated | 2 | 89.24 | 86.49 | 2.75 | 0.00 | 89.24 |
| Generated | 4 | 48.87 | 47.53 | 1.33 | 0.00 | 48.87 |
| Generated | 8 | 30.81 | 29.55 | 1.26 | 0.00 | 30.81 |
| Generated | 16 | 31.03 | 28.28 | 2.75 | 0.00 | 31.03 |
| Release CPU CI | 4 | 142.77 | 140.71 | 2.06 | 0.00 | 142.77 |
| Release CPU CI | 8 | 139.71 | 120.27 | 19.44 | 0.00 | 139.71 |
| Release GPU CI selection | 8 | 168.98 | 163.84 | 5.14 | 0.00 | 168.98 |

Five-second time-weighted averages, including the final partial bin. The 95% CPU column uses the same bins.

![Assigned worker slots and used physical cores](worker-and-core-utilization.png)
