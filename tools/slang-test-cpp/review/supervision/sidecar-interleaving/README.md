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

## Reproduce on Windows

Use the frozen Windows executable alongside its matching SDK and name a fresh output directory for each command. The first two commands use the original compiler throughout. The third builds a private compiler launcher with Visual Studio and runs the two coordinators under the same controlled conditions. Each experiment acquires the workstation measurement mutex. The launcher delays affect elapsed time, so these runs contribute correctness evidence only. [Control driver](../../../debug_sidecar_control.py) · [Test-only compiler launcher](../../../sidecar-interleave.cpp.in)

```powershell
python -B tools/slang-test-cpp/debug_sidecar_control.py $stockExe "$out/stock-normal" $harness --stock
python -B tools/slang-test-cpp/debug_sidecar_control.py $frozenExe "$out/prototype-normal" $harness
python -B tools/slang-test-cpp/debug_sidecar_control.py $frozenExe "$out/coordinated" $harness --interleave --repetitions 3
```
