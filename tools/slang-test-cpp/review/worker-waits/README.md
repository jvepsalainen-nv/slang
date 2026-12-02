# Native test-server waits in the generated-suite utilization dip

**Fix the native Windows stdin wakeup first.** A server peeks at its request pipe, sees no bytes, briefly yields, then calls Windows `Sleep` with increasing timeouts. The coordinator can write a complete request during that sleep. In the late file phase, 75.8% of in-flight request time at four servers and 52.8% at eight was spent in a directly timed polling sleep **after the write had completed**. One-millisecond sleep requests that overlapped this delay lasted a median of 12.35 ms and 10.71 ms respectively. The p95 durations were 15.47 and 15.69 ms. [Polling loop](../../../../source/core/slang-http.cpp) · [Windows sleep implementation](../../../../source/core/windows/slang-win-process.cpp) · [Per-window results](results.json)

![Worker input sleeps, in-flight RPCs, process-tree CPU, physical disk reads and writes, and GPU activity over time at four and eight servers](worker-waits.png)

## What the workers were doing

The shaded interval runs from the first of the final 2,000 initial file groups entering the scheduling queue through the last group entering it. All four full runs queued the same 4,248 initial file groups in the same order. Work carried into or out of this interval varies with scheduling. Every overlapping native request in each of these windows was a `slangc` call and joined to its worker PID, process creation time and request ID. A worker-second is one second on one worker, so overlapping requests accumulate independently. [Four-server request joins](4-poll-requests.jsonl.gz) · [Eight-server request joins](8-poll-requests.jsonl.gz)

| Polling during the matched file phase | 4 servers | 8 servers |
|---|---:|---:|
| Window since launch | 56.61–64.60 s | 32.75–35.42 s |
| Mean CPU cores / mean in-flight calls | 0.81 / 3.87 | 2.11 / 7.61 |
| Requests with a measured post-write sleep / overlapping requests | 2,016 / 2,024 | 1,094 / 2,093 |
| Post-write polling sleep / in-flight worker-seconds | 23.48 / 30.97 | 10.71 / 20.31 |
| Native service after accepting the request | 6.80 worker-s | 8.43 worker-s |
| Main thread sampled in Windows DelayExecution / in-flight samples | 162 / 200 | 60 / 131 |
| Physical disk reads / writes, MB/s | 0.007 / 0.76 | 0.002 / 4.71 |
| Mean physical disk queue length | 0.026 | 0.030 |
| Suite GPU engine activity / whole-device busy | 0% / 0% | 0% / 0.75% |

The queue stayed supplied at both caps. At each cap, the workers together recorded about 4.8 MB of logical reads across the window and zero hard faults. Process I/O includes cached files and pipe traffic. The fixture drive transferred very little data on reads. The WDDM counters reported valid suite GPU contexts throughout both windows with zero engine usage. An early control interval at 5–15 seconds showed substantial suite GPU activity in both runs. These measurements and the native wait timestamps identify a transport delay for these compiler requests. Per-file disk latency, very short GPU activity and wait stacks elsewhere in the suite remain outside the resolution of this capture. [One-second four-server timeline](4-poll-timeline.json) · [One-second eight-server timeline](8-poll-timeline.json) · [Microsoft GPU scheduler counter description](https://devblogs.microsoft.com/directx/gpus-in-the-task-manager/)

## Changing only the stdin wait policy

The same diagnostic native server ran with either its existing poll loop or the existing opt-in blocking pipe read. Blocking input arms a read only after the framing parser has consumed available bytes and needs more input on its dedicated, indefinitely waiting stdin. The original framing, coordinator deadlines, worker process boundary and output reservations apply in both arms. Both use the bounded-read coordinator, the corrected compiler DLL and the same eight physical performance cores. [Diagnostic implementation](../../../slang-test-cpp-review/server-profile/wake.patch) · [Blocking stream wrapper](../../../slang-test-cpp-review/server-profile/wake-input.h)

| Servers | Complete generated suite, poll → block | Matched file phase, poll → block | Phase mean cores, poll → block | Post-write input wait, poll → block |
|---:|---:|---:|---:|---:|
| 4 | 105.17 → 86.02 s | 8.00 → 3.12 s | 0.81 → 2.76 | 23.48 → <0.001 worker-s |
| 8 | 58.53 → 52.84 s | 2.67 → 1.87 s | 2.11 → 4.85 | 10.71 → 0.006 worker-s |

These are single instrumented runs per setting on one Windows workstation, with independent fresh fixtures, matched worker and device caps, normal retries and non-overlapping measured process trees. Polling on the uninstrumented server in the preceding experiment produced 0.75 and 2.26 mean cores in the corresponding window, close to the traced 0.81 and 2.11. All four diagnostic runs preserved every stock first, retry and final signal across 6,880 IDs, including 192 failures. Each exited 1 with an empty process tree after cleanup. Direct protocol controls exercised split frames, two requests in one write, an invalid method followed by a valid request, and EOF with both complete and truncated input. The immediate warm-unit control measured median round trips of 16.04 ms on stock, 15.98 ms in diagnostic polling mode and 0.38 ms with blocking input (60 observations per setting). [Uninstrumented control](../source-reads/README.md) · [Fresh protocol checks](pipe-control.zip)

**After the pipe change, profile the coordinator between consecutive group submissions.** With blocking input the queue had zero pending groups **and** at least one free server for 1.98 of 3.12 seconds at four servers and 1.77 of 1.87 seconds at eight. At eight servers the remaining in-flight calls averaged 3.79. Native service accounted for 6.55 of 7.08 in-flight worker-seconds. Timing source-read readiness, metadata revalidation, directive parsing and submission on the producer would distinguish the remaining causes. The trace establishes available worker capacity without assigning that time to any one producer function. Keep stock as the production gate while reviewing the Windows pipe change.

## Measurement and reproduction

Server-side timestamps bracket each positive-duration poll sleep and the alternative blocking stdin read. The request service trace starts after the parser accepts the message. The coordinator records dispatch, write duration, time to first reply byte, remaining read time, decode duration and ACK. The analysis intersects each wait on the same worker lifetime with the request and cohort intervals. Subtracting the measured receive/decode durations from the ACK gives a conservative latest write-completion time because ACK logging follows decoding and output checks. A further 10 µs allowance covers timestamp alignment and truncation. Only wait time after that point and before native service starts enters the reported lower bound. Idle time between requests contributes zero. Whole physical sleep duration and the portion overlapping an outstanding request are recorded separately. [Native wait probe](../../../slang-test-cpp-review/server-profile/input-wait.h) · [Correlation code](../../../slang-test-cpp-review/server-profile/wait_review.py)

A separate observer samples the process tree and main-thread scheduler states, fixture-drive physical counters, per-PID WDDM GPU engines and whole-device NVML utilization at approximately 160 ms intervals. CPU uses cumulative Windows Job Object accounting. Disk and GPU averages weight each interval by its overlap with the phase. The per-process GPU metric sums engine utilization and can exceed 100% when engines run concurrently. Windows denied kernel stack profiling for this account, so this evidence uses direct user-mode timing and sampled scheduler states. The binary and build inputs are included alongside the four raw captures. [Observer](../../../slang-test-cpp-review/server-profile/wait_sampler.py) · [Diagnostic executable and build record](diagnostic-server.zip) · [Four-server poll](4-poll.zip) · [Four-server block](4-wake.zip) · [Eight-server poll](8-poll.zip) · [Eight-server block](8-wake.zip)

From the trial checkout, use the SDK and stock ledgers from the bounded-read experiment and an unused evidence directory. The harness serializes runs with the shared workstation mutex.

~~~powershell
$tool = 'tools/slang-test-cpp-review/server-profile'
$h = '../slang-rust-trial/tools/slang-test-rs/trial'
$prev = '../output/cpp-runner/source-reads'
$base = "$prev/build/Release/bin"
$out = '../output/cpp-runner/worker-waits-reproduction'
$hist = '../output/cpp-runner/production-trial/v3/resources-generated-8/history.json'
python -B "$tool/build.py" --wake-variant --trace-input-waits --bin $base --candidate "$base/slang-test-cpp.exe" --external ../slang/external --harness $h --out "$out/sdk"
python -B "$tool/wait_trial.py" --source ../slang --harness $h --sdk "$out/sdk/Release/bin" --history $hist --out "$out/arms"
python -B "$tool/pipe_control.py" "$base/test-server.exe" "$out/sdk/Release/bin/test-server.exe" "$out/pipe-control" $h
python -B "$tool/wait_review.py" "$out/arms" "$out/review" $prev --harness $h
# Use Python with ReportLab, Pillow and pypdfium2 to render the chart.
python -B "$tool/plot_waits.py" "$out/review" "$out/review/worker-waits.png"
~~~
