# Native test-server diagnostic

This Windows experiment uses a private copy of the Release SDK. The two C++ coordinators, compiler, render tools and unit registries retain their measured binary identities. Only the `test-server.exe` entry in the private layout is replaced. The primary coordinator matrix uses the original native server throughout.

The diagnostic overlay starts from the source at `783706505`. Its per-process TSV records request ID, unit or tool, UTC start, exclusive stage durations, encoded reply bytes, session and library cache misses, and CPU time accumulated by that server process while the call ran. Child-process CPU is excluded. On Windows, individual short calls can measure zero CPU because of the operating system counter’s resolution. A request that kills its worker has no completion row. The coordinator fault ledger records that loss.

The timed stages cover incoming JSON parsing, protocol setup, DLL and unit lookup, global session acquisition, native tool execution, Slang command-line argument processing and compilation, native unit execution, native-to-JSON conversion, JSON text serialization and pipe writes. The `render-test` entry includes shader compilation and GPU operations inside the existing tool DLL. Driver utilization is device-wide. The evidence supports a device-wait attribution only where the wait itself was observed.

Native meta-tests also launch servers. Windows reused six PIDs in the full default prototype run with polling. Each server log includes the kernel process creation timestamp in its filename. The analyzer joins each coordinator dispatch to the worker lifetime active at that time and checks the request ID before attributing a completion. Stock has no coordinator dispatch ledger, so its native stage totals include servers launched inside meta-tests. The whole-tree wall and CPU measurements include those processes for both runners.

## Pipe wakeup experiment

The native input stream peeks for bytes and the framing loop backs off while it waits. The optional Windows variant arms one synchronous read when the parser has examined its buffered bytes and an indefinite server-side stdin wait would sleep. The original parser owns content length, message boundaries, EOF and protocol errors. Output framing, isolation, request concurrency and the coordinator’s request deadlines are the same in both variants. Finite waits and other connections keep their existing behavior.

Build into a new local directory using the same `$dist`, `$harness`, and `$exe` as the [coordinator reproduction](../README.md#build-and-reproduce-locally).

```powershell
$server = 'tools/slang-test-cpp-review/server-profile'
$out = '../output/cpp-runner/server-reproduction'
python -B "$server/build.py" --wake-variant --bin $dist --external ../slang/external --candidate $exe --out "$out/sdk" --harness $harness
python -B "$server/pipe_control.py" "$dist/test-server.exe" "$out/sdk/Release/bin/test-server.exe" "$out/pipe-control" $harness
python -B "$server/experiment.py" --source ../slang --harness $harness --runtime "$out/sdk" --calibration ../output/cpp-runner/production-trial --selection ../output/rust-runner/production-trial/matched-compiler-tree/include-files.txt --out "$out/paired"
```

The latency control sends the same native UTF-8 unit request with immediate, 2 ms and 35 ms gaps, rotates stock/poll/wake order, and exercises pipelined requests, split frames, an invalid method, a final request followed by EOF, and a truncated frame. The suite experiment compares both coordinators on the same instrumented executable with wakeup off and on. It uses independent fresh fixtures, eight physical cores, eight workers and the shared workstation mutex. Per-request timestamps are written to files outside the fixture and the JSON-RPC stream. The experiment has one repetition of each full suite per setting, and three each of the compiler-only and mixed controls.

The optional CUDA replay uses the NVIDIA CUPTI 13.0.85 Windows package and CUDA Toolkit 13.0 headers. Extract the wheel into a private SDK directory. Set $cupti to its nvidia/cu13 directory and $cuda to the Toolkit root. A minimal Toolkit installation can supply the missing crt headers using the nvidia-cuda-crt 13.0.48 wheel's nvidia/cu13/include directory with --crt-include. Both diagnostic arms use the same binary and native tool DLLs. Only the traced arm loads the per-process activity collector. [NVIDIA CUPTI activity documentation](https://docs.nvidia.com/cupti/main/main.html)

~~~powershell
python -B "$server/build.py" --cuda-activity --bin $dist --external ../slang/external --candidate $exe --out "$out/cuda-sdk" --harness $harness
python -B "$server/cuda_activity.py" --source ../slang --harness $harness --candidate "$out/cuda-sdk/Release/bin/slang-test-cpp.exe" --cupti $cupti --cuda $cuda --out "$out/cuda-replay"
~~~
