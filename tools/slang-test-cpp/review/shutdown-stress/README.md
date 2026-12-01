# High-concurrency shutdown stress

These runs used the original Release test-server and the intermediate coordinator with SHA-256 `a2511abe7266b0b9ab63c2d5004158e65aa0af105aa09251d89eda167e37abdd`. The two-second shutdown grace exposed slow native teardown under 16-worker load. Each head-to-head pair shared the same eight physical performance cores and native worker ceiling. [Commands, samples and ledgers](index.json) · [Per-worker shutdown results](summary.json)

| Suite | Servers | Stock elapsed | Prototype elapsed | Stock peak commit | Prototype peak commit |
|---|---:|---:|---:|---:|---:|
| Generated | 16 | 63.93 s | 69.26 s | 25.77 GiB | 25.51 GiB |
| Default | 16 | 439.48 s | 402.07 s | 64.19 GiB | 55.39 GiB |

All 6,880 generated first and final verdicts matched. On default, all 21,892 final verdicts matched. Stock retried replayContextLoadLatestReplay. On generated, the prototype detected two native processes emitting unframed stdout at shutdown. On default, thirteen workers exceeded the two-second grace after the final case. The prototype cleaned their trees. Its elapsed time includes forced teardown, so this build’s measurements do not establish orderly native retirement. [Original worker wire reproducer](../native-server/raw-stdout/summary.json)

The mixed control covered 168 passing cases in every arm. One P-core with one server took 25.64 s on stock and 23.12 s on the prototype. Sixteen workers on eight P-cores and eight E-cores took 12.28 s and 8.27 s respectively. These experiments changed both available CPUs and worker count. They provide hardware-scaling controls alongside the fixed-eight-core oversubscription measurements.

## Frozen Windows coordinator at sixteen servers

The scored executable retired all 16 workers before its 30-second deadline in each suite. On default, retirement took **2.45–2.74 s per worker** with a median of 2.56 s. All 16 would have crossed the intermediate build’s two-second limit. On generated, the slowest retirement took 0.27 s. Each suite recorded two unsolicited stdout writes during shutdown, one of 2,571 bytes and one of 138 bytes. The workers exited normally and the prototype flagged the protocol faults. [Per-worker times, exit status, output excerpts and case differences](scored-shutdown.json)

| Suite | Runner | Elapsed s | Mean cores | Seconds ≥7.6 cores | Peak tree commit |
|---|---|---:|---:|---:|---:|
| Default | Stock | 453.31 | 5.87 | 45 | 65.41 GiB |
| Default | Scored prototype | 408.31 | 6.45 | 50 | 55.12 GiB |
| Generated | Stock | 63.21 | 6.08 | 0 | 24.27 GiB |
| Generated | Scored prototype | 69.88 | 5.14 | 10 | 26.41 GiB |

Both runners selected the same 21,892 default and 6,880 generated cases and produced one matching final verdict per case. On default, stock retried `replayContextLoadLatestReplay` while the prototype passed it on the first attempt. All generated first attempts matched. The default prototype used at least 7.6 cores for 12.2% of its parent wall time. These are single pairs at 16 workers on eight physical cores.
