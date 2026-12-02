# Two native units share the current directory's SPIR-V debug sidecars

`SlangcSeparateDebugInfoOutput` snapshots `*.dbg.spv` in the current directory before and after a compilation that should fail. It expects no new sidecar. A second unit, `SlangcCoverageManifestOutput`, deliberately compiles with separate debug info, finds the new sidecar in that same directory, and removes it. Two native servers running in one fixture share this directory. [Reader and its checks](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-unit-test/unit-test-stdin-compile.cpp#L1185-L1225) · [Writer and its checks](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/slang-unit-test/unit-test-stdin-compile.cpp#L1078-L1131)

The first scored default pair on eight cores reported a stock first-attempt failure at the reader's explicit-stdout, whole-program assertion. Its retry passed. Six ordinary repetitions of each arrangement below passed on both coordinators. In the scored prototype's parallel shared fixture the units overlapped for 4.72–4.96 seconds in every repetition. These ordinary repetitions established group overlap. They did not capture the order of the reader's two directory snapshots and the writer's file creation. [Stock runs](stock-normal.json) · [Scored prototype runs](prototype-normal.json) · [Original full-suite stock log and ledger](../../arms/default-8-r1-stock.zip)

| Arrangement | Stock | Scored prototype |
|---|---:|---:|
| One server, shared fixture | 6/6 pairs passed | 6/6 pairs passed |
| Two servers, shared fixture | 6/6 pairs passed | 6/6 pairs passed |
| Two concurrent coordinators, private fixture per unit | 6/6 pairs passed | 6/6 pairs passed |
| Two servers, shared fixture, coordinated native sidecar write | 3/3 reader failures | 3/3 reader failures |

For the coordinated runs, a test-only launcher in a private SDK layout delayed the two relevant compiler invocations. It called the original compiler with the original command line, standard streams and working directory. After the reader took its first snapshot, the writer's compiler exited zero and left a real `.dbg.spv` file. The launcher held the writer until the reader's compiler exited with status 2 and its unit checked the directory again. Both coordinators reported the same reader assertion as the original full-suite stock run. The writer passed each time. This reproduces a sufficient cause for the observed failure. The original run did not trace those compiler invocations. [Marker times, filenames, binary hashes and outcomes](coordinated.json) · [Verification](verification.json) · [All six native logs](native-logs.zip)

## Corrected coordinator

The supplemental coordinator reserves the shared `*.dbg.spv` directory scan for the two affected unit IDs before assigning a worker. It releases that reservation when the complete unit group finishes. In six Windows repetitions of each arrangement and one Linux repetition of each arrangement, both tests passed in every run. When both tests used the same fixture, the admission and release times showed zero overlap even with two available workers. The independently launched private-fixture tests also passed. The 56-run measurement matrix uses the earlier frozen prototype. [Windows case and admission records](sidecar-protected.json) · [Linux case and admission records](sidecar-linux-protected.json)

## Full-suite and process supervision checks

The supplemental Windows executable subsequently ran both full suites on eight performance cores with eight workers. Its generated run matched the first scored stock run on all 6,880 case records. Its default run matched all 21,892 final verdicts. The reader accounted for the only difference in the default case records. Stock reported a pending failure followed by a pass, and the supplemental executable passed on its first attempt. Both prototype runs exited 1, as stock did, and the external supervisor verified zero remaining processes. The reader released its reservation 12 microseconds before the writer was admitted in each run. The schedule audit found no reservation or accounting errors in either trace. [Admission and release timestamps](full-intervals.json) [Full-suite results](sidecar-full.json) · [Raw full-suite traces and console logs](sidecar-full.zip)

The same supplemental source passed 69 supervisor controls on each operating system. All three Linux forced-death controls with a detached descendant also passed, with zero processes requiring an external kill. [Control archives](corrected-index.json) · [Windows executable](../../executables/windows-sidecar.zip) · [Linux executable](../../executables/linux-sidecar.zip)

## Repeat the controlled interleaving on Windows

Use the frozen Windows executable alongside its matching SDK and name a fresh output directory for each command. The first two commands use the original compiler throughout. The third builds a private compiler launcher with Visual Studio and runs the two coordinators under the same controlled conditions. Each experiment acquires the workstation measurement mutex. The launcher delays affect elapsed time, so these runs contribute correctness evidence only. [Control driver](../../../../slang-test-cpp-review/debug_sidecar_control.py) · [Test-only compiler launcher](../../../../slang-test-cpp-review/sidecar-interleave.cpp.in)

```powershell
python -B tools/slang-test-cpp-review/debug_sidecar_control.py $stockExe "$out/stock-normal" $harness --stock
python -B tools/slang-test-cpp-review/debug_sidecar_control.py $frozenExe "$out/prototype-normal" $harness
python -B tools/slang-test-cpp-review/debug_sidecar_control.py $frozenExe "$out/coordinated" $harness --interleave --repetitions 3
python -B tools/slang-test-cpp-review/debug_sidecar_control.py $correctedExe "$out/protected" $harness --require-reservation
```
