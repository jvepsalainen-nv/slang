# Device-key ordering in the independent C++ test runner

This experiment tests whether grouping render calls by their full graphics-device descriptor cuts device creation or peak residency and shortens the Windows Release default suite. The executable is `slang-test-cpp.exe`. Its coordinator comes from review revision `0b27208bf`. The fixture revision is `f09b2bbfe` in both studies. The prototype uses the compiler, native worker, render-test module, unit module and cost history of the four-patch arm in the upstream experiment. Its native binary hashes differ from the pristine upstream arm’s. [Pinned upstream experiment and per-arm protocols](../tot-device-order/README.md)

**Keep individual request ordering experimental.** Against FIFO with the same worker selection, key preference took 376.78 versus 375.85 seconds in the first full suite and 379.47 versus 377.07 seconds in the reverse repeat. That is 1.66 seconds slower on average, or 0.44%. Successful graphics-device creations changed from 357 to 356 and from 331 to 352. Peak cached devices changed from 70 to 70 and from 70 to 69. Sampled peak adapter memory fell by 0.77 GiB in the first comparison and rose by 3.14 GiB in the second. Both paired case histories matched stock. [Measurements](measurements.md)

Preferring a matching device key for the next individual request slightly increased average residency in both repeats. FIFO and key ordering averaged 41.46 and 41.60 cached graphics-device entries in repeat one, then 40.96 and 41.13 in repeat two. Whole-file ordering changed the mean from 41.65 to 40.86 and from 40.99 to 41.59. To reproduce, sum the time each graphics entry spent cached across all workers and divide by parent wall time. All worker caches recorded their releases. [Device-seconds, exact mean residency and input archive hashes](../tot-device-order/residency-duration.json) · [Lifecycle analysis](../../../slang-test-cpp-review/tot_device_order.py) · [Raw FIFO trace](r1-fifo.zip) · [Raw key-ordered trace](r1-key.zip)

Whole-file ordering had a more consistent effect on sampled peak adapter memory. It fell from 19.13 to 15.26 GiB and from 19.32 to 17.97 GiB. Successful device creations increased by four and two. The time difference changed direction between repeats, with a mean of 378.91 seconds for file order and 378.06 seconds for the instrumented normal order. These figures support testing whole-file ordering on an affected GPU for memory pressure. Neither ordering method earned a default change for CI speed on this host. [Whole-file utilization](utilization-normal-file.png) · [Request-order utilization](utilization-fifo-key.png)

The renderer confirmed the full descriptor of all 4,597 eligible calls on every instrumented full run. In the two key-ordered runs, only 400 and 468 selections saw multiple eligible requests ready for an available worker. The broker overtook 110 and 131 earlier cross-file pairs, of which 67 and 86 also reversed at pipe-write start. Worker affinity already gave FIFO 211 and 201 consecutive matches to the last acknowledged key. Key ordering produced 215 and 248. A ten-entry cache can satisfy a request even when its key differs from that of the previous call. The added ordering opportunity was small relative to the complete suite. [Native request and cache audits](results.json)

The current standalone executable took 374.97 and 380.49 seconds in the bracketing runs. Its mean was 377.73 seconds versus 378.13 seconds with individual key ordering. All ten full-suite runs matched the authoritative stock ledger on every first result, retry and final disposition across 21,887 cases. On this workstation stock reported 20,651 passes, 1,003 ignored cases and 233 failures. [Current prototype versus individual key order](utilization-current-key.png)

Every full prototype comparison matched 7,409 eligible shader outputs, 17 native executables after normalization, the native method sequence per case, and all 142 normalized recording sessions. Stock produced 126 sessions in its historical comparison run, of which 123 matched the prototype. The 142/142 recording result applies within the prototype comparisons. Every timed process tree drained. In the focused controls, cancellation completed accounting for 32/32 cases with zero writes from cancelled requests. Killing a migrated worker after its pipe write produced one native replay on the replacement worker and one terminal result per case. [Supervisor traces](supervisor-controls.zip) · [Exclusive timing intervals](exclusive-intervals.json)

| Mode | File admission | Eligible render call |
|---|---|---|
| Normal | Existing dependency-safe history scheduler | Runs on the file handler’s home worker |
| File | Stable sort of the eligible file positions by the sequence of device keys | Runs on the home worker |
| FIFO | Existing history scheduler | Oldest eligible ready request, with affinity for an available worker’s last acknowledged key |
| Key | Existing history scheduler | A bounded ready window allows a later request with a matching key to run first |

FIFO and Key use the same eight workers, lease rules, worker preferences and admission window. Normal versus File measures the whole-file change. FIFO versus Key measures the effect of choosing requests by key. Normal versus Key includes the cost of the new dispatch path. Every scored arm uses the same eight physical performance cores and the same ten-entry native cache.

## What can move

The [native request scheduler design](../tot-request-order/request-ordering.md) specifies how file ownership, physical worker leases, queue deadlines and starvation protection interact.

The calibration records the native renderer’s full descriptor for each owning file, case and explicit backend. The frozen manifest has 4,597 such identities over 1,033 eligible files, covering 17 distinct keys. Eligibility is restricted to public-session compute handlers whose outputs and dependencies passed the file-level checks. A file’s native handler still issues its own calls synchronously, in order. Separate eligible handlers may lend their ready render calls to another worker. Each worker services one outstanding call at a time.

The original handler retains its reporter, output paths, case identity and dependency reservations. Unknown calls, fully isolated requests and outer retries stay on their home lane. Unclassified groups reserve their home lane throughout group execution. The physical worker lease spans the original call and any transport replay. Worker crashes, replacement, quarantine, cleanup and native error reporting continue through the existing supervisor.

## What the measurements establish

The trial checks the candidate key against what the renderer actually observed on the serving process. Each arm records the eligible argument multiset, ready order, worker selection and monotonic time immediately before each native pipe write. This distinguishes queue overtakes that changed actual dispatch order from worker migration and from changes in OS scheduling after dispatch.

Graphics creations and peak retained cache entries come from per-worker cache events. Adapter-wide sampled VRAM and peak process-tree commit describe separate resources. The experiment does not measure the driver’s private context pool directly. A rollout decision also requires matching case histories, native request methods, shader outputs, executables and normalized replay sessions on the same workload.

The full runs execute in Normal, File, FIFO, Key order followed by the reverse order. Two runs of the current standalone executable bracket that sequence. These reference runs use the same test-server and SDK and omit per-request key tracing. Their times expose the combined cost of research instrumentation and dispatch changes. The harness stages isolated fixtures and holds the shared workstation measurement lock. A focused workload exercises all four policies before full-suite timing.

The initial cancellation control exposed an invalid assumption about native argument ordering. The upstream compute handler prepends `-Xslang -O0` ahead of the shader path. Requiring the path in argument zero excluded every candidate request. The classifier now recognizes that prefix using the runner's optimization-option parser and verifies the exact source at its resulting position. All preflight runs precede the scored measurements.

To reproduce from the completed pinned upstream experiment, run the following command from the review checkout. The three arguments identify a fresh output directory, the earlier trial and the existing local experiment harness.

Use a Python environment containing ReportLab, Pillow and pypdfium2 to reproduce the utilization figures.

```powershell
python -B tools/slang-test-cpp-review/prototype_key_trial.py ../output/cpp-runner/prototype-key-f09b2bb ../output/cpp-runner/tot-key-fullsdk-f09b2bb ../slang-rust-trial/tools/slang-test-rs/trial
```
