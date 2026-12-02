# Native replay isolation and corrected runner trial

**Roll out the recorder fix for review and use the corrected coordinator as an opt-in workstation runner. Keep stock as the required gate.** The original replay overwrite is reproducible and fixed. The corrected Windows deployment preserved conflicting-reply and denied-write failures, and completed both full suites with empty process trees. The generated pair matched on every reported outcome. The default pair had a genuine Vulkan numeric failure on the prototype that passed on stock. The previous five-pair timing study and this one corrected pair per suite support local evaluation. The frequency of that failure under the new schedule and performance on other machines remain open.

The prototype also increases the maintained C++ runner source from 14,421 to 16,940 lines (+17.5%). The 451-line admission and scheduling implementation accounts for only part of that increase. [Source and executable size](code-size.md)

## Corrected full suites

Both coordinators used the same compiler DLL, one logical CPU on each of eight physical performance cores, eight server and device slots, native Release retries and fresh staged fixtures. The two prototype runs finished 15.7% sooner on default and 11.8% sooner on generated. These are one paired observation per suite. The previously published five-pair medians belong to the earlier deployment. The 11 measured full-suite and diagnostic intervals were disjoint. The smallest measured gap between verified tree cleanup and the next launch was 7.38 seconds. [Launch and cleanup intervals](intervals.json)

| Full suite | Case IDs | Stock / prototype seconds | Stock / prototype mean cores | Stock / prototype peak tree GiB | Different finals |
|---|---:|---:|---:|---:|---:|
| Default | 21,892 | 430.57 / 363.10 | 5.25 / 6.03 | 41.98 / 35.79 | 1 |
| Generated | 6,880 | 77.85 / 68.67 | 4.47 / 4.81 | 14.09 / 13.26 | 0 |

In time-weighted five-second bins, default stock spent 45 seconds at or above 7.6 cores (10.5% of wall time), versus 75 seconds on the prototype (20.7%). Neither generated run reached that threshold. All four runners exited 1 for suite failures. Every selected case had exactly one final verdict. The prototype left zero descendants at the supervisor grace check in both runs. Stock left one mspdbsrv.exe process each time. All four process trees were empty after cleanup. [Complete summaries](full-suites.json) · [Default case differences](default-differences.jsonl.gz) · [Generated case differences](generated-differences.jsonl.gz)

On generated, all 6,880 first and final signals agreed, with 6,603 passes, 192 failures, 67 expected failures and 18 ignored. On default, the Vulkan warped-sampling case passed on stock and failed on the prototype. Stock wrote −0.977 for the first float. The prototype wrote −0.908. Line 290 accepts negative magnitudes from 0.940 through 0.999. Four fresh focused invocations per runner all passed. The earlier private-cache control also captured a stock failure at −0.906. The runner preserved the native check. The effect of concurrency on how frequently the shader produces an out-of-range value is unmeasured. [Both retained buffers and focused runs](vulkan-warped-sampling.json) � [Historical stock and prototype failure](../outputs/default-control/README.md#a-vulkan-output-outside-the-checked-range)

The complete fixture audit compared 14,069 staged source files and every retained change. All differences outside the selected test trees were in the three native replay directories. Stock and prototype each retained 142 automatic recordings per suite. Within each pair, 141 recordings matched exactly across every relative file, including side blobs. In the remaining recording the filesystem proxy returns the canonical path of a file under the fresh fixture. The blob contained exactly that path and the stream contained exactly its SHA-1 hex digest. Substituting only this verified identity reconciled the last recording in both suites. Neither historical corruption signature recurred. The regression and full-suite audit check the stream and index bytes together. [All sessions and file hashes](full-suites.json) · [Audit implementation](../../../slang-test-cpp-review/replay_trial_review.py)

## Faults and retained outputs

The corrected deployment passed 87 Windows supervision controls in three repetitions (seeds 17, 17 and 31), including forced parent death, contradictory replies and bounded stderr. The six native write controls compared writable output, a locked empty file and a locked file with passing bytes on both runners. The generated suite lost two native workers on different cases and their fresh retry workers, with all four failures recorded. Each prototype suite also reported two unsolicited-stdout shutdown faults. The summaries preserve PID, stage, case and replay information. [Supervisor injections](supervision.zip) � [Native write controls](denied-write.zip) � [Full-suite events](full-suites.json)

The generated test tree had 558 changed paths on both sides. Of these, 556 matched exactly, one text file agreed after path normalization and one serialized module agreed after removing a verified declaration-pointer literal. Default had 13,872 changed paths on both sides. Of the 57 byte differences, 32 SPIR-V files matched after debug-path substitution, 14 serialized modules had matching successful native dumps, and the two binary text dumps matched after decoding and normalizing path or PE metadata. [Generated path audit](generated-outputs.zip) � [Generated module fields](generated-layout-module.json) � [Default path audit](default-outputs.zip) � [Native module and binary checks](default-triage.zip)

The nine remaining default paths comprise three warped-sampling buffers, one CPU buffer whose last four elements are unchecked, two last-writer artifacts that match isolated stock producers, and three serialized products. For the latter three, the complete bytes reconcile after replacing exact fixture paths or two verified declaration-pointer literals. In the source-map archive the DXIL payload and source map also match. Each pointer has a single use as operand zero of a high-level declaration decoration. The fixed-path stock/prototype/stock control reran 56 producing files (132 selected cases per invocation). Across all 57 outputs, 43 matched in all three invocations, two matched one stock repetition and twelve varied even between stock repetitions. [Per-path evidence](default-residuals.json) � [Retained bytes](residual-bytes.zip) � [Fixed-path reruns](same-path.zip) � [Whole-fixture manifests](fixtures.zip)

The default suite also compiles 13 native test programs into the SDK bin directory. The run protocols identify these separately from the deployed binaries. In a private SDK we removed every program before each of three invocations, then checked every program's output and retained PE bytes. All 39 compiles and executions passed. Stock and prototype matched for all 13 programs after accounting for the PE timestamp fields and the temporary export filename. The second stock run matched on twelve. Its class-com.exe used a shorter temporary name and retained a different normalized file hash, with identical machine code. [Programs, PE field comparisons and console ledgers](executable-programs.zip)

## The overwrite

The native recorder previously opened `stream.bin` and `index.bin` in a directory named from the local time to the millisecond. Two processes could select the same directory and both write offset zero. Successful Slang units could therefore leave a spliced stream even when their reported verdicts agreed. The change claims the leaf with a single filesystem create operation. A collision advances to a fixed-width suffix. An explicitly supplied `SLANG_RECORD_PATH` still names the caller's exact directory. [Recorder source](../../../../source/slang-record-replay/replay-context.cpp) · [Previously damaged stream and index bytes](../outputs/generated-fixture/README.md)

Four native test servers ran different recorder units against the same directory. The control reserved 1,000 timestamp directories containing sentinel bytes, then released the servers into that interval. Original stock overwrote three reservations. With the corrected DLL, three servers chose the same millisecond, selected three distinct suffixes, and preserved all 1,000 reservations. All four fresh stream/index pairs matched their respective isolated references. The regression uses the real test-server, the native unit plugin and the normal pipe protocol. [Results](collision.json) · [Reference and collision recordings](collision.zip) · [Regression driver](../../../slang-test-cpp-review/replay_collision_control.py)

## Why utilization falls and what sixteen means

![Generated CPU, device busy and requests in flight for both runners at the three worker caps](generated-cpu-gpu.png)

The three columns in the original chart all use the same eight physical performance cores. In the 35�50 s interval with eight servers the prototype used 0.39 CPU cores on average. Its ready queue was empty for 14.94 of 15 seconds. Only 2.26 native calls were in flight on average even though 2,393 file groups were submitted in that interval. Seven whole-device GPU samples ranged from 0% to 2%. At sixteen slots, from 30�45 s, the queue was empty for 14.95 s, only 3.10 calls were in flight and CPU use averaged 0.73 cores. Six GPU samples were zero and one was 6%. In the four-slot run the queue was empty for 6.08 of the inspected 15 seconds and averaged 3.21 calls in flight. [Exact windows and GPU samples](chart-data.json) � [Published CPU comparison](../generated-core-utilization.png)

The prototype sorts expensive file groups first. Its producer then reads each source, constructs native directives and requirements, and submits the completed group. Once it reaches the many short generated cases the servers can consume groups faster than that one producer creates them. Stock's worker threads each prepare and execute their assigned file, allowing several source reads at once. In a separate build of the scored prototype, clocks around the native calls measured **14.82 of seconds 30�45 in file preparation, including 14.62 seconds inside File::readAllText**. The producer began 2,710 source reads in the window, with a median read time of 6.25 ms. The timer includes opening, reading and closing the file. The data do not distinguish filesystem, filter driver, cache and OS scheduling contributions inside that call. The late rise in CPU use coincides with dispatch of the native unit registry. [Per-file probe and instrumentation patch](prep-probe.zip) � [Results and five-second bins](diagnosis.json)

| Generated diagnostic, 16 servers | Physical allocation | First native-unit report s | Time from that report to exit s | Wall s |
|---|---|---:|---:|---:|
| Stock | 8 P | 38.86 | 27.90 | 66.77 |
| Prototype, history | 8 P | 48.78 | 19.87 | 68.65 |
| Prototype, compatible | 8 P | 45.33 | 25.15 | 70.48 |
| Prototype, history, coordinator event trace disabled | 8 P | 52.19 | 20.16 | 72.34 |
| Stock | 8 P + 8 E | 31.02 | 25.22 | 56.23 |
| Prototype, history | 8 P + 8 E | 41.59 | 18.14 | 59.74 |

In the published eight-core chart, doubling prototype servers from eight to sixteen saved 3.08 s. Stock gained 15.71 s and finished 6.67 s ahead at sixteen slots. In the diagnostic repeat, stock led by 1.88 s. The prototype reached the first unit report 9.92 s later and recovered 8.03 s from there to exit. With sixteen physical cores the original stock lead was 1.43 s and the repeat lead was 3.51 s. Here the prototype reached the first unit report 10.58 s later. All diagnostic arms agreed on the 6,880 final verdicts. In both repeated stock controls the latest-replay unit needed a retry; here it used the original recorder. These absolute gaps are single-pair observations. Changing order shifted work between phases, and disabling event output did not remove the file-phase delay. The measured source-read bottleneck makes bounded parallel reads an appropriate next experiment. File-group output reservations, parser order where required, and test-server isolation can all remain in force. [Collected diagnostic runs](diagnosis.json) � [Coordinator file producer](../../coordinator.cpp) � [Stock file dispatch](../../../slang-test/slang-test-main.cpp)

The default suite responds differently to oversubscription. With sixteen servers on the same eight cores it took 408.31 s on the prototype, compared with 359.07 s at eight. Tree CPU time grew from 2,187 to 2,634 CPU-seconds. The same 270 neural requests occupied servers for a combined 816 versus 1,040 seconds. Device memory exceeded 90% in 40 of 190 samples versus one of 167. This identifies increased service cost under contention. Paging and attribution of individual GPU waits would need per-process tracing. On sixteen actual physical cores the prototype finished the default suite in 306.05 s versus 383.26 s on stock, with one differing final verdict. [Service time by test directory](default-oversubscription.json) � [Physical-core controls](../physical-scaling/README.md)

Keep whole-device GPU busy, memory activity and VRAM alongside CPU, requests and ready depth. A busy GPU can belong to another worker, and two-second sampling can miss short kernels. To attribute a specific host wait, correlate its worker PID and request interval with kernel and synchronization events. The existing per-worker CUDA control demonstrated this distinction. [Native CUDA trace](../native-server/README.md)

## Reproduction on the trial workstation

Use an unused evidence directory and the SDK layout containing both stock and the native-stderr coordinator. The build helper stages the pinned fixture sources and overlays the recorder implementation. It installs the new compiler in a private copy of the Release layout. The compiler build sets the standard-module name and install directory to version 2026.23 explicitly. A discarded first build retained the CMake cache's 0.0.0 directory and added 37 generated-suite failures in the stock control. The corrected configuration reproduced every original generated stock final. [Rejected and corrected stock ledgers](rejected-build.json) The published compiler binary reproduces the tested deployment. Independent rebuilds can contain different build metadata. [Build configuration and digests](build.json) · [Corrected compiler DLL](corrected-compiler.zip) · [Coordinator executable](../supervision/native-stderr/windows-executable.zip)

~~~powershell
$tool = 'tools/slang-test-cpp-review'
$h = '../slang-rust-trial/tools/slang-test-rs/trial'
$v = '../output/cpp-runner/production-trial/v3'
$out = '../output/cpp-runner/replay-isolation-reproduction'
python -B "$tool/build_replay_runtime.py" --source ../slang --harness $h --bin "$v/native-stderr/build/Release/bin" --out $out
$bin = (Resolve-Path "$out/matched/Release/bin").Path
python -B "$tool/replay_collision_control.py" "$v/native-stderr/build/Release/bin/test-server.exe" "$bin/test-server.exe" "$out/matched-collision" $h
foreach ($suite in 'generated','default') {
    foreach ($arm in 'stock','prototype') {
        $opts = @('--source','../slang','--harness',$h,'--bin',$bin,'--out',"$out/matched-$suite-8-$arm",'--suite',$suite,'--workers','8')
        if ($arm -eq 'prototype') {
            $opts += @('--runner',"$bin/slang-test-cpp.exe",'--order','history','--history',"$v/resources-$suite-8/history.json")
        }
        python -B "$tool/measure.py" @opts
        if ($LASTEXITCODE -ne 0) { throw "Measurement harness failed for $suite $arm" }
    }
    python -B "$tool/retained_outputs.py" --left "$out/matched-$suite-8-stock" --right "$out/matched-$suite-8-prototype" --repo ../slang --harness $h --out "$out/$suite-outputs"
}
python -B "$tool/replay_trial_review.py" --evidence $out --old $v --harness $h --out "$out/review"
~~~

The historical scaling controls use the scored executable and original compiler so their phase measurements can be compared to the published chart. The console observer polls complete native reporter lines every 100 ms. Its first report for each registry includes any output buffering and time spent in the first case. See the run archives for exact commands, affinities and timing samples. [Diagnostic runner](../../../slang-test-cpp-review/diagnose_generated.py) · [GPU chart generator](../../../slang-test-cpp-review/plot_generated_gpu.py)
