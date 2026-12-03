# Fixed GPU worker placement on eight physical performance cores

Each pair shows observations in run order. The stock reference uses its frozen renderer. All other rows use the same instrumented renderer. The peak entry count sums simultaneously observed live graphics cache entries across traced processes. A process that exits without recording a cache clear can make that estimate too high. Native device contexts and uncached allocations are outside this metric.

| Servers | Mode | Wall seconds | Mean CPU cores | Distinct graphics-cache PIDs | Peak graphics entries | Graphics creates | Peak adapter VRAM GiB | Different case histories vs frozen stock |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 8 | reference | 38.21 | 3.53 | — | — | — | 10.33 | reference |
| 8 | stock | 38.23 / 34.75 | 3.53 / 4.07 | 8 / 8 | 63 / 61 | 108 / 105 | 11.01 / 9.31 | 0 / 0 |
| 8 | unrestricted | 27.14 / 27.55 | 5.07 / 5.11 | 8 / 8 | 59 / 60 | 81 / 92 | 10.87 / 11.61 | 0 / 0 |
| 8 | floating | 58.88 / 56.86 | 2.18 / 2.24 | 8 / 8 | 62 / 62 | 95 / 83 | 9.56 / 9.21 | 0 / 0 |
| 8 | fixed | 60.26 / 58.38 | 2.12 / 2.17 | 2 / 2 | 18 / 18 | 59 / 56 | 4.47 / 4.89 | 0 / 0 |
| 16 | reference | 35.78 | 4.76 | — | — | — | 18.9 | reference |
| 16 | stock | 35.54 / 35.1 | 4.83 / 4.75 | 16 / 16 | 111 / 109 | 130 / 124 | 23.43 / 19.47 | 0 / 0 |
| 16 | unrestricted | 28.67 / 29.29 | 5.65 / 5.47 | 16 / 16 | 107 / 105 | 118 / 120 | 22.1 / 20.66 | 0 / 0 |
| 16 | floating | 65.91 / 65.84 | 2.17 / 2.21 | 16 / 16 | 108 / 109 | 122 / 120 | 13.86 / 14.53 | 0 / 0 |
| 16 | fixed | 53.18 / 55.28 | 2.38 / 2.3 | 2 / 2 | 18 / 18 | 70 / 66 | 4.47 / 4.8 | 0 / 0 |

## Fixed owners against floating permits

- At 8 servers the two wall-time reductions were -2.3% and -2.7%. The median observed reduction was -2.5%.
  - Pair 1 used 8 / 2 slots for device groups and 8 / 2 graphics-cache PIDs. 0 cases had different native call sequences. Supervisor faults were 0 / 0. Uncleared cache traces were 0 / 0.
  - Pair 2 used 8 / 2 slots for device groups and 8 / 2 graphics-cache PIDs. 0 cases had different native call sequences. Supervisor faults were 0 / 0. Uncleared cache traces were 0 / 0.
- At 16 servers the two wall-time reductions were 19.3% and 16.0%. The median observed reduction was 17.7%.
  - Pair 1 used 16 / 2 slots for device groups and 16 / 2 graphics-cache PIDs. 0 cases had different native call sequences. Supervisor faults were 0 / 0. Uncleared cache traces were 0 / 0.
  - Pair 2 used 16 / 2 slots for device groups and 16 / 2 graphics-cache PIDs. 0 cases had different native call sequences. Supervisor faults were 0 / 0. Uncleared cache traces were 0 / 0.

[Design, selection and reproduction](README.md) · [Per-arm cache, cleanup and evidence](results.json) · [Every differing case or native method sequence](case-and-method-differences.jsonl.gz)
