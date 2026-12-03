# Scheduling headroom on the Windows workstation

Corrected local Windows CI selections. One invocation per configuration and a separate required GPU follow-up.

The clock runs from coordinator launch to parent exit. Worker occupancy counts admitted groups until group completion. Native calls are counted from dispatch through reply acknowledgement or fault. A call includes pipe I/O, native execution and result verification. Process-tree CPU includes the coordinator, test-servers and their descendants. An assigned group can be executing, waiting on a reply or waiting for a child or device. CPU use alone cannot distinguish those waits.

| Suite | Cores | Servers | Wall s | Mean assigned slots | Mean outstanding native calls | Mean cores | All slots assigned, % of wall | ≥95% CPU, % of wall | CPU work / cores, s | Phase resource floor, s | Maximum saving at fixed costs, s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Debug CPU CI | 4 | 4 | 859.14 | 3.93 | 3.26 | 3.85 | 96.9 | 86.7 | 827.19 | 843.07 | 16.06 |
| Debug CPU CI | 4 | 8 | 894.30 | 7.32 | 6.10 | 3.89 | 84.9 | 92.3 | 869.32 | 821.54 | 24.98 |
| Release CPU CI | 4 | 4 | 197.98 | 3.92 | 2.46 | 3.51 | 97.4 | 42.9 | 173.84 | 193.97 | 4.01 |
| Release CPU CI | 4 | 8 | 203.97 | 7.28 | 4.76 | 3.56 | 82.3 | 56.4 | 181.76 | 185.67 | 18.30 |
| Release GPU CI selection | 8 | 8 | 191.64 | 7.37 | 7.24 | 4.96 | 91.3 | 0.0 | 118.88 | 182.87 | 8.77 |
| Release GPU CI selection (required follow-up) | 8 | 8 | 9.65 | 0.95 | 0.00 | 1.55 | 0.0 | 0.0 | 1.87 | 9.16 | 0.49 |

## Where unused core-seconds fell

Windows Job Object CPU counters are sampled at about 250 ms. Each interval's CPU is apportioned uniformly over the overlapping admission states. Columns sum to allocated core-seconds minus measured CPU, within rounding. Signed estimates retain counter quantization. The empty-queue column includes discovery, transitions, serial retries and shutdown. Early discovery can change that column. Eligibility uses the queue, output reservations and device permits observed at that instant.

| Suite | Servers | All slots assigned | Free slot, eligible group | Free slot, blocked queue | Free slot, empty queue | Total unused core-s |
|---|---:|---:|---:|---:|---:|---:|
| Debug CPU CI | 4 | 84.73 | 0.07 | 0.00 | 42.99 | 127.79 |
| Debug CPU CI | 8 | 27.76 | 0.18 | 0.00 | 72.00 | 99.94 |
| Release CPU CI | 4 | 81.40 | 0.08 | 0.00 | 15.08 | 96.56 |
| Release CPU CI | 8 | 41.10 | 0.23 | 0.00 | 47.53 | 88.86 |
| Release GPU CI selection | 8 | 473.47 | 0.53 | 0.00 | 108.10 | 582.09 |
| Release GPU CI selection (required follow-up) | 8 | 0.00 | 0.00 | 0.00 | 62.28 | 62.28 |

## What reordering alone could save in the initial file phase

The resource floor holds measured group durations fixed and allows every group to be ready at the start. It takes the maximum of total service divided by slots, longest group, device service divided by permits, and total service holding each exclusive path. The whole-run phase floor above sums the floors of the sequential file and native-unit phases. The separate CPU floor assumes the same CPU work. Both floors can overlap, so their maximum is the tighter joint bound. Neither proves an attainable runtime. The measured-release floor also respects each observed enqueue time. The feasible replay uses longest-ready-first ordering at those enqueue times, which themselves depend on the bounded queue. Contention or faster native execution can change group costs and total CPU work.

| Suite | Servers | Observed s | Resource floor s | Max saving with earlier discovery s | Max saving at measured releases s | Feasible replay s |
|---|---:|---:|---:|---:|---:|---:|
| Debug CPU CI | 4 | 746.70 | 738.33 | 8.37 | 0.00 | 746.70 |
| Debug CPU CI | 8 | 764.10 | 695.09 | 69.01 | 0.00 | 764.10 |
| Release CPU CI | 4 | 143.48 | 142.28 | 1.20 | 0.00 | 143.48 |
| Release CPU CI | 8 | 149.71 | 134.69 | 15.01 | 0.00 | 149.71 |
| Release GPU CI selection | 8 | 176.58 | 171.47 | 5.11 | 0.00 | 176.58 |
| Release GPU CI selection (required follow-up) | 8 | 9.16 | 9.16 | 0.00 | 0.00 | 9.16 |

Five-second time-weighted averages, including the final partial bin. The 95% CPU column uses the same bins.

![Assigned worker slots and used physical cores](worker-and-core-utilization.png)
