# Bounded source reads on eight physical cores

The old middle-of-run collapse largely disappeared at 16 servers, became shorter and shallower at eight, and remained visible at four. Read-ahead kept the native servers supplied during the file phase. With four servers, the queue contained work throughout the lowest 15 seconds, yet the process tree used only 1.01 cores on average. With 16 servers, even the lowest 15-second interval inside the suite, excluding the first and last five seconds, averaged 7.00 cores.

The follow-up worker trace attributes most of the remaining late-file RPC time to native stdin polling sleeps after a request arrives. It compares blocking input at both server counts and correlates the waits with CPU, storage and GPU activity. [Worker wait diagnosis](../worker-waits/README.md)

## Generated suite

Each entry is one exclusive Windows Release run on the same eight physical performance cores (affinity mask `0xc03c03`). The stock, serial and parallel columns respectively use the authoritative coordinator, the previous prototype and the new prototype. Each configuration used the same compiler, native workers, case selection, normal retries and server/device cap. Both prototypes used the same history ordering. Each ran from a fresh fixture with shared warm OS and driver caches. [Measured intervals](intervals.json) · [Per-arm results and archives](results.json)

| Servers | Stock wall | Serial wall | Parallel wall | Time saved vs serial | Mean cores, stock / serial / parallel | Peak process-tree commit GiB, stock / serial / parallel |
|---:|---:|---:|---:|---:|---|---|
| 4 | 137.58 s | 110.11 s | 103.57 s | 5.9% | 2.70 / 3.27 / 3.47 | 8.20 / 7.78 / 7.91 |
| 8 | 77.82 s | 67.98 s | 59.66 s | 12.2% | 4.72 / 5.08 / 5.74 | 14.70 / 12.82 / 13.27 |
| 16 | 62.17 s | 67.50 s | 54.14 s | 19.8% | 6.16 / 5.35 / 6.77 | 24.37 / 26.32 / 26.33 |

![Previous prototype with serial reads and new prototype with parallel reads, at four, eight and sixteen server slots](serial-vs-parallel.png)

![Stock C++ and the new prototype, at four, eight and sixteen server slots](generated-core-utilization.png)

## Where utilization changed

All six prototype runs queued the same 4,248 initial file groups in exactly the same order. The table measures the same work in every prototype run, from queuing the first of the final 2,000 groups through queuing the last one. Queue-empty time measures the absence of pending file groups. Mean in-flight counts native requests awaiting a reply. The CPU columns measure the entire process tree. [Queue, CPU and GPU interval measurements](results.json)

| Servers | Time to enqueue final 2,000, serial → parallel | Queue empty, serial → parallel | Mean in-flight, serial → parallel | Lowest 15-second file-phase CPU, serial → parallel |
|---:|---:|---:|---:|---:|
| 4 | 12.47 → 8.04 s | 12.40 → 0.00 s | 1.86 → 3.87 | 0.61 → 1.01 cores |
| 8 | 10.26 → 3.05 s | 10.22 → 0.01 s | 2.52 → 7.64 | 1.05 → 4.99 cores |
| 16 | 11.07 → 1.90 s | 11.03 → 0.43 s | 3.20 → 13.99 | 0.90 → 6.32 cores |

The last column searches every contiguous 15 seconds between the first and last initial file arrivals. A shorter dip is visible in the five-second chart. The lowest complete five-second interior bin rose from 0.62 to 0.84 cores at four servers, 0.64 to 3.08 at eight, and 0.52 to 6.33 at sixteen. At eight servers the final 2,000 arrivals occupied 7.64 native calls on average and used 2.26 cores during those 3.05 seconds. Both whole-device GPU samples there showed 0% busy. At four servers all four samples in the corresponding 8.04 seconds showed 0%. The sixteen-server cohort fell between GPU samples. Short GPU work is possible. The samples establish that little CPU was used by some outstanding requests; identifying the exact wait requires per-worker traces.

Sixteen servers gave the shortest generated-suite run, 5.52 seconds quicker than eight, and consumed 26.33 GiB peak tree commit versus 13.27 GiB. It averaged 6.77 of eight cores and spent 15 seconds in five-second bins averaging at least 7.6 cores. The eight-server configuration spent zero such bins at that threshold.

## Isolation and failure handling

The coordinator reads only the selected source files ahead. At most eight reader threads each hold one pending or in-progress source. Four servers use four readers. A single server uses the existing synchronous path. The coordinator consumes sources in order, validates their modification times and delegates a failed speculative read or changed timestamp to the native reader with its normal retries. Directive parsing, ordered subtests, output reservations, module provenance and native worker execution keep their existing owners. This is a per-run read-ahead window over staged test inputs. Modification times are the invalidation signal for outside edits. [Coordinator](../../coordinator.cpp) · [Native parser](../../../slang-test/slang-test-main.cpp)

- All nine runs reported the same 6,880 IDs, first signals, retry reports and final verdicts. There were 6,603 passes, 192 failures, 67 expected failures and 18 ignores. Every ID received exactly one final verdict. All nine exited 1.
- The six prototype traces respected output reservations and slot limits, verified eight dependent module inputs against their producers per run, and reconciled the event and console case sets. Each of the three parallel runs recorded four native worker/connection losses and two unsolicited-stdout shutdown faults. All three reached the grace check with zero descendants. Stock left one at each grace check. All nine process trees were empty after cleanup.
- Each fixture had 558 retained changes under the generated test tree. Across all six comparisons, 556 matched byte for byte, one matched after fixture-path substitution and one serialized module differed only in a verified declaration-pointer literal. Each run retained 142 structurally valid replay sessions. Across each pair, 140 matched byte for byte and two contained the exact fixture file identity or private SDK path for the same glslang DLL. Checking the path blob, its digest in the stream and every other member reconciled all 142. [File and replay comparisons](results.json)
- A four-reader control held two sources open with reads denied, rewrote a later source while the coordinator retried the second locked file, and checked a following sibling. Both failures retained native attempts two and three and exactly one failing verdict each. Discovery printed both updated directives and the sibling in order. The executable also passed 87 supervisor injections with zero discrepancies. [Source-read control and log](source-read-control.zip) · [Supervisor controls](supervision.zip)

Keep bounded reads in the opt-in C++ prototype. The generated-suite evidence supports the change at all three caps. Stock remains the required production gate. This experiment covered the generated suite with one run per configuration.


## Reproduction on the trial workstation

Use an unused output directory and the corrected Release SDK from the replay trial. The native compiler and test-server are shared inputs. The measured serial and parallel coordinators are available as binaries. Each measurement stages a fresh copy of the pinned suite, takes the workstation mutex, applies the CPU affinity to the process tree, and saves the command, binary hashes, case log, CPU and GPU samples and cleanup status. The prototype arms also save the admission and RPC events. [Corrected SDK and serial coordinator](../replay-isolation/README.md#reproduction-on-the-trial-workstation) · [Measured parallel executable](parallel-reader-executable.zip)

~~~powershell
$tool = 'tools/slang-test-cpp-review'
$h = '../slang-rust-trial/tools/slang-test-rs/trial'
$out = '../output/cpp-runner/source-reads-reproduction'
$corrected = (Resolve-Path '../output/cpp-runner/replay-isolation/matched/Release/bin').Path
$history = '../output/cpp-runner/production-trial/v3/resources-generated-8/history.json'
python -B "$tool/build.py" --bin $corrected --external ../slang/external --harness $h --out "$out/build"
# Make a separate writable SDK layout for the stock and serial arms. Tests create executables next to the runner.
New-Item -ItemType Directory -Force "$out/control/Release" | Out-Null
Copy-Item -LiteralPath $corrected -Destination "$out/control/Release/bin" -Recurse
foreach ($slots in 4,8,16) {
    foreach ($side in 'stock','serial','prototype') {
        $bin = if ($side -eq 'prototype') { "$out/build/Release/bin" } else { "$out/control/Release/bin" }
        $opts = @('--source','../slang','--harness',$h,'--bin',$bin,'--suite','generated',
                  '--workers',$slots,'--physical-cores',8,'--out',"$out/generated-$slots-r1-$side")
        if ($side -ne 'stock') { $opts += @('--runner',"$bin/slang-test-cpp.exe",'--order','history','--history',$history) }
        python -B "$tool/measure.py" @opts
        if ($LASTEXITCODE -ne 0) { throw "Measurement harness failed for $side $slots" }
    }
}
python -B "$tool/source_read_control.py" "$out/build/Release/bin/slang-test-cpp.exe" "$out/read-control" $h
python -B "$tool/source_read_review.py" $out ../slang "$out/review" $h
# Use a Python environment with ReportLab, Pillow and pypdfium2.
python -B "$tool/plot.py" $out generated "$out/review/generated-core-utilization.png"
python -B "$tool/plot.py" $out generated "$out/review/serial-vs-parallel.png" --reference serial
~~~

The measured launch order is recorded separately. Each ZIP contains a SHA-256 manifest. The nine run archives include the original logs and samples, per-case console signals, and hashes of every replay member. The compressed output comparisons list both sides of each retained file change. [Measured intervals](intervals.json) · [Results and archive inventory](results.json) · [Offline archive verifier](../../../slang-test-cpp-review/verify_archives.py)
