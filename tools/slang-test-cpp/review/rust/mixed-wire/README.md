# Native workload in the mixed CPU/GPU control

All three scored runners passed the same 168 cases. Stock took 9.55 seconds, the C++ prototype took 7.31 seconds and the frozen Rust candidate took 7.20 seconds. Each time is one complete invocation. The C++ and Rust times differ by 0.11 seconds, and this single pair does not establish a repeatable speed difference. [Scored times and case reports](../README.md)

A functional rerun of the scored C++ executable forwarded each request byte-for-byte to the original native server and recorded its method and parameters. The server wrote its replies directly to the coordinator. Worker PID and request ID connected each forwarded message to its case. All eight workers acknowledged their work and exited cleanly after one shutdown request each. Case outcomes were byte-identical to the scored C++ ledger. The elapsed time for this diagnostic rerun is excluded from the comparison. [Raw forwarded requests, coordinator events, console and case ledger](capture.zip) · [Archive digest](index.json)

| Evidence from the mixed control | Result |
|---|---:|
| Identical shader source files across stock, C++, Rust and the capture | 21 of 21 |
| C++ and Rust native render dispatches | 168 each |
| Cases with identical methods and parameters | 126 |
| CUDA and LLVM cases with an extra explicit C++ language option | 21 each |
| Render output files with identical bytes in all four fixtures | 168 of 168 |

For the 42 CUDA and LLVM cases, C++ supplied one additional argument, `-slang`. In each command the device had already been selected explicitly. The pinned renderer defaults to Slang input. Parsing `-slang` selects that same input language and sets a fallback device. The parser consults the fallback only when a device has not already been selected. Both calls therefore select the same device, Slang front end and pass-through setting. The identical output hashes independently cover all 42 cases. [Default input language](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/render-test/options.h#L54-L61) · [Language names](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/source/core/slang-render-api-util.cpp#L17-L26) · [Device and language selection](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/render-test/options.cpp#L330-L367) · [Native compiler settings](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/render-test/render-test-main.cpp#L1837-L1854)

The capture checks the recorded SHA-256 identities of the C++ coordinator, native server and renderer. It compares its requests with the original Rust event stream and hashes the actual source and output files in the scored and capture fixtures. Reproduce from the C++ review checkout after the mixed controls finish, preserving their fixture directories and choosing a fresh destination. [Capture and reconciliation script](../../../../slang-test-cpp-review/mixed_wire_control.py) · [Case and source hashes](summary.json)

```powershell
python -B tools/slang-test-cpp-review/mixed_wire_control.py ../slang ../slang-rust-trial/tools/slang-test-rs/trial ../output/cpp-runner/production-trial/v3/paired ../output/cpp-runner/reproduction/mixed-wire
```
