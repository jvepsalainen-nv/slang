# First measured coordinator on eight physical cores

These runs used executable SHA-256 76fb77af7f92a973b62842b1698652bba38f99315ab73092bae14ae5c7d4033e and the original Release test-server. The subsequent shutdown fault injections disqualified this executable from the rollout decision. Its complete first pair provides the initial worker occupancy and native waiting diagnosis. [Source checkpoint](https://github.com/jvepsalainen-nv/slang/commit/62cb2576b) · [Shutdown regressions](../supervision/shutdown/shutdown-probes-frozen.json) · [Evidence index](index.json)

| Suite | Runner | Parent s | Mean cores | Seconds at or above 7.6 cores | Peak tree commit |
|---|---|---:|---:|---:|---:|
| Default | Stock | 418.68 | 5.28 | 45 | 41.98 GiB |
| Default | First prototype | 361.80 | 6.06 | 55 | 35.83 GiB |
| Generated | Stock | 78.47 | 4.51 | 0 | 13.34 GiB |
| Generated | First prototype | 74.13 | 4.52 | 0 | 13.22 GiB |

Both default arms reported the same 21,892 IDs and final verdicts. Stock retried replayContextLoadLatestReplay. The prototype passed that test on its first attempt. The generated pair matched every first and final verdict for 6,880 IDs.

For 309.47 s of the 361.80 s default prototype run, an eligible CPU group waited while all eight worker slots were assigned. Only 0.139 idle slot-seconds coincided with eligible queued work. In the 250–255 s window, native calls occupied an average of 7.76 slots while the tree used 5.25 CPU core-equivalents. CUDA-tagged cases accounted for 26.13 of the 38.82 occupied slot-seconds. Two device-wide GPU samples averaged 36% busy. A backend label includes CPU preparation, native execution and result handling. The samples do not partition the wait between host and device.

Across 21,278 acknowledged default-suite exchanges, write-to-first-response-byte took 2,540 cumulative worker-seconds. The remaining measured coordinator write, read and JSON decode stages totaled about 1.34 worker-seconds. A process blocked on its native call cannot admit another test into that slot. Giving the coordinator a deeper queue alone would recover little of this interval. [Default prototype trace and phase model](default-8-r1-prototype.zip) · [Generated prototype trace](generated-8-r1-prototype.zip)
