# Full Release CPU CI repeat after an LLVM output-open failure

The first four-patch scheduled run reported permission denied (errno 13) when render-test opened the LLVM determinant output for writing. The per-case output file was empty. Stock and the buffer, blocking-input and compatible-order controls all wrote the same 50 bytes. The native implementation retries EACCES up to five opens, with delays of 100, 200, 300 and 400 ms. The captured diagnostic identifies the operation and error code. It does not identify a process holding the path. [Pinned native output-open implementation](https://github.com/jvepsalainen-nv/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/render-test/render-test-main.cpp)

The repeat ran the complete local Windows Release CPU selection on the same four physical cores and four test servers with the same scheduled executable, worker, compiler, history and CI options. Each run used a fresh fixture and private SDK.

| Arm | Elapsed s | Mean cores | Peak tree GiB | Final failures | Determinant reports | LLVM output bytes | Survivors at grace / after cleanup |
|---|---:|---:|---:|---:|---|---:|---:|
| stock | 281.32 | 2.51 | 8.89 | 40 | pass | 50 | 1 / 0 |
| original | 213.82 | 3.42 | 7.63 | 41 | pending-failure, fail | 0 | 0 / 0 |
| repeat | 218.33 | 3.52 | 7.90 | 40 | pass | 50 | 0 / 0 |

| Comparison | Different case histories | Different executables | Matched / first / second normalized recordings |
|---|---:|---:|---:|
| stock-vs-original | 1 | 0 | 142 / 142 / 142 |
| stock-vs-repeat | 0 | 0 | 142 / 142 / 142 |
| original-vs-repeat | 1 | 0 | 142 / 142 / 142 |

The repeat passed the determinant test on its first attempt and reproduced the stock output byte-for-byte. The original scheduled failure remains part of the CI comparison.

The original and repeated scheduled runs differed in native request sequences for 0 cases. The archive compares every retained fixture change and includes each differing case history. [Measurements, binary identities and worker diagnostics](results.json) · [Full repeated run](repeat.zip) · [Case and fixture comparisons](comparisons.zip)

Run the following command after the Release CPU scheduled arm has completed. [Reproduction driver](../../../../slang-test-cpp-review/stock_port_ci_repeat.py)

```powershell
python -B tools/slang-test-cpp-review/stock_port_ci_repeat.py ../output/cpp-runner/stock-ports ../output/cpp-runner/rollout-corrections ../slang-rust-trial/tools/slang-test-rs/trial
```
