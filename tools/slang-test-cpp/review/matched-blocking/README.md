# One physical core per Slang test server

Stock and the blocking-read C++ prototype ran both complete Windows suites with 1, 2, 4, 8 and 16 native servers. At each setting the coordinator, test servers and child processes shared an affinity mask containing the same number of physical cores as servers. Windows could move any process between the selected cores. The workstation supplied performance cores at 1, 2, 4 and 8. The 16-core allocation added eight efficiency cores. Scaling from 8 to 16 therefore changes both core count and core composition. [Processor topology and frozen executable hashes](matrix.json)

Each cell below gives stock first and prototype second. Time saved is the percentage reduction in wall time relative to stock at the same allocation. CPU is measured across the process tree. Near-saturation uses time-weighted five-second means at or above 95% of the allocated cores. Peak memory is whole Windows job commit. The charts show the two CPU traces against elapsed seconds and include startup and drain.

With one server on one core, the prototype shortened default from **2,513.42 to 2,131.34 s (15.2%)** and generated from **505.12 to 325.92 s (35.5%)**. All first and final signals and all 142 recording payloads matched in both one-core pairs. The generated suite improved at every allocation. Default improved by only 3.7% at two cores and 0.2% at four, then by 27.1% at sixteen. The table’s eight-on-eight row is the preselected first pair. The separate five-pair medians at eight give 19.3% on default and 30.0% on generated. [Full repeated comparison](../blocking-default/README.md)

The eight fresh matched-core pairs agreed on all final verdicts. There were three first-attempt differences across those pairs, all on stock and passing on retry. Every selected case had one final report, every schedule audit passed, and all process trees were empty after cleanup. The 52 distinct full-suite intervals include the 36 fixed-eight runs and the 16 fresh matched-core runs. The minimum gap between verified cleanup and the next launch was 7.38 s. [Case differences](case-differences.json) · [Retained outputs and worker faults](results.json) · [Measurement intervals](intervals.json)

## Generated suite

| Cores and servers | Wall time in seconds | Prototype time saved | Mean CPU cores | Allocation used | Peak tree memory in GiB | Seconds at ≥95% CPU |
|---:|---:|---:|---:|---:|---:|---:|
| [1](generated-1-r1/pair.json) | 505.12 / 325.92 | +35.5% | 0.58 / 0.87 | 58.4 / 86.7% | 3.02 / 2.86 | 60.0 / 155.0 |
| [2](generated-2-r1/pair.json) | 280.31 / 178.94 | +36.2% | 1.21 / 1.81 | 60.4 / 90.6% | 5.33 / 4.82 | 45.0 / 100.0 |
| [4](generated-4-r1/pair.json) | 157.94 / 108.55 | +31.3% | 2.44 / 3.63 | 61.0 / 90.7% | 7.79 / 7.28 | 35.0 / 70.0 |
| [8](../blocking-default/generated-8-r1/pair.json) | 79.55 / 54.53 | +31.4% | 4.40 / 6.43 | 54.9 / 80.3% | 13.52 / 12.87 | 0.0 / 10.0 |
| [16](generated-16-r1/pair.json) | 55.53 / 44.94 | +19.1% | 8.39 / 11.35 | 52.4 / 71.0% | 22.61 / 20.48 | 0.0 / 15.0 |

![Generated utilization at 4, 8 and 16 cores and servers](generated-core-utilization.png)

![Generated utilization at 1 and 2 cores and servers](generated-core-utilization-low-slots.png)

## Default suite

| Cores and servers | Wall time in seconds | Prototype time saved | Mean CPU cores | Allocation used | Peak tree memory in GiB | Seconds at ≥95% CPU |
|---:|---:|---:|---:|---:|---:|---:|
| [1](default-1-r1/pair.json) | 2,513.42 / 2,131.34 | +15.2% | 0.77 / 0.91 | 77.0 / 90.5% | 12.66 / 12.15 | 575.0 / 755.0 |
| [2](default-2-r1/pair.json) | 1,315.03 / 1,266.54 | +3.7% | 1.52 / 1.79 | 76.1 / 89.3% | 16.22 / 15.98 | 350.0 / 565.0 |
| [4](default-4-r1/pair.json) | 721.22 / 719.88 | +0.2% | 2.98 / 3.55 | 74.6 / 88.9% | 22.68 / 23.43 | 190.0 / 355.0 |
| [8](../blocking-default/default-8-r1/pair.json) | 443.89 / 344.39 | +22.4% | 5.07 / 6.41 | 63.4 / 80.1% | 41.62 / 37.85 | 35.0 / 70.0 |
| [16](default-16-r1/pair.json) | 390.86 / 284.76 | +27.1% | 7.80 / 10.48 | 48.7 / 65.5% | 65.21 / 49.66 | 0.0 / 45.0 |

![Default utilization at 4, 8 and 16 cores and servers](default-core-utilization.png)

![Default utilization at 1 and 2 cores and servers](default-core-utilization-low-slots.png)

## Why higher CPU use did little for four-server default

On four physical cores, the prototype and stock completed default in **719.88 and 721.22 s** with identical first and final signals. The prototype averaged 3.55 cores versus 2.98 for stock, but consumed 2,559 versus 2,152 tree CPU-seconds. Comparing the prototype's four-server runs across affinities locates the increase in Windows kernel-mode CPU time: **1,052 CPU-seconds on four cores** versus **645 on eight cores**. Its user-mode totals were **1,507 and 1,511 CPU-seconds**. Stock's kernel-mode totals were 674 and 642 CPU-seconds. The job counters cover all descendants and do not identify a particular kernel operation. Both affinities have one pair. [Four-core default pair](default-4-r1/pair.json) · [Prototype four-core job counters](default-4-r1-prototype.zip) · [Prototype eight-core job counters](../blocking-default/default-4-r1-prototype.zip)

## What changed at sixteen servers

| Suite | Eight physical cores, stock / prototype | Sixteen physical cores, stock / prototype | Prototype time saved by adding eight efficiency cores |
|---|---:|---:|---:|
| Generated | 62.89 / 55.73 s | 55.53 / 44.94 s | 10.79 s (19.4%) |
| Default | 437.60 / 448.14 s | 390.86 / 284.76 s | 163.38 s (36.5%) |

Both comparisons held the server and device ceilings at sixteen. On default the prototype took 2.4% longer than stock when the sixteen servers shared eight performance cores. With eight additional efficiency cores it took 27.1% less time than stock. Stock itself gained 46.74 s from the larger allocation. Generated took 19.1% less time on the prototype than on stock at sixteen physical cores. The two suites matched all final verdicts at sixteen physical cores. Stock retried the replay-context unit in both suites and the prototype passed it on its first attempt. Each allocation has one timing pair. [Fixed-eight default](../blocking-default/default-16-r1/pair.json) · [Matched-sixteen default](default-16-r1/pair.json) · [Matched-sixteen generated](generated-16-r1/pair.json)

At sixteen physical cores, both suites retained **142 common replay payloads** after normalizing fixture and SDK paths. Stock produced an extra copy of the ten-byte recording written by the replay unit that retried. On default, stock also wrote three otherwise matching payloads under `.slang-replays-test`. The prototype wrote those three under `.slang-replays`, matching the two-server stock reference. This accounts for the stricter directory-and-payload audit reporting 139 matches on default. The stored per-session members show where the content was written. They cannot establish which in-process state transition selected the directory. [Replay roots, multiplicities and member hashes](replay-destinations-16.json)

For the prototype, all native requests matched across the two sixteen-server allocations by case, attempt, replay and method. On default, adding eight efficiency cores reduced startup plus file work from **420.43 to 260.74 s**, accounting for 159.69 s of the 163.38 s saving. The tree used a similar total amount of CPU, **2,964 versus 2,983 CPU-seconds**, but averaged **6.62 versus 10.48 cores**. The aggregate time spent in the 20,191 non-neural file requests fell from 4,352 to 2,575 overlapping worker-seconds. The median sampled GPU busy reading rose from 15% to 20%. For generated, the file phase fell from 31.35 to 25.03 s and total tree CPU rose from 363 to 510 CPU-seconds. The two suites therefore have different scaling costs. [Phase boundaries and matched request timings on both allocations](physical-core-effect.json)

## Run protocol

The four new allocations used one stock/prototype pair per suite. The eight-on-eight comparison uses the preselected first pair from the five-repetition fixed-eight trial. The order of stock and prototype alternated between suites at each new allocation. All pairs used fresh fixture directories, the pinned Release executables, the same corrected compiler DLL, the same test selection, normal Release retries and shared warm OS and driver caches. The prototype used the frozen scheduling history for each suite. Server and device ceilings equaled the number of allocated cores. The launcher verified the coordinator and full process-tree affinity and recorded when cleanup finished. A workstation-wide mutex serialized the runs and audits. [Fixed-eight trial](../blocking-default/README.md) · [Launch and verified-empty intervals](intervals.json)

For each suite and allocation, the pair record covers case IDs, attempts and final dispositions, changed fixture paths, replay sessions, emitted native programs, worker faults, process cleanup and the SDK binary comparison. The adjacent stock and prototype ZIPs contain case ledgers, the full command, CPU and device samples and fixture manifests. Prototype archives include the worker event stream. Eight-on-eight evidence lives in the fixed-eight trial. [All pair metrics](results.json) · [Case-level differences](case-differences.json) · [Additional output comparisons](residual-evidence.jsonl.gz) · [Emitted native executables](native-programs.zip)

## Reproduce the comparison

The matched sweep rebuilds its SDK layouts from the frozen fixed trial, verifies each runner, worker and compiler hash, and checks CPU affinity before accepting each arm. The review helper compares the 16 new timing intervals with all 36 fixed-trial intervals. Use the reproduction commands from the review tools directory, retaining both raw trial roots and their staged fixtures until the output audits finish. [Sweep and chart commands](../../../slang-test-cpp-review/README.md#one-physical-core-per-test-server) · [Measurement driver](../../../slang-test-cpp-review/matched_core_sweep.py) · [Matched-pair audit](../../../slang-test-cpp-review/matched_core_review.py) · [Offline archive verification](../../../slang-test-cpp-review/verify_archives.py)
