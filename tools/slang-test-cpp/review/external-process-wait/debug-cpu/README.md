# Windows Debug CPU CI selection with a timed external-child wait

The local comparison uses four physical performance cores and four test servers. The two diagnostic arms ran the same instrumented executable, timed wait first and yield second. Frozen stock and the frozen four-patch port are the corresponding previous runs. Each arm used a fresh fixture and private SDK.

| Coordinator | Elapsed s | Coordinator CPU-s | Tree CPU-s | Peak tree GiB | External waits | Empty polls | CPU-s in output loop |
|---|---:|---:|---:|---:|---:|---:|---:|
| stock | 920.42 | 178.78 | 3033.14 | 8.52 | — | — | — |
| frozen | 869.20 | 441.05 | 3349.06 | 8.17 | — | — | — |
| wait | 806.91 | 26.03 | 3055.31 | 8.02 | 69 | 11075 | 0.141 |
| yield | 872.97 | 403.03 | 3336.41 | 8.87 | 69 | 121090521 | 377.156 |

| Comparison | Different case histories | Different executables | Matched / first / second recordings | Different native sequences |
|---|---:|---:|---:|---:|
| stock-vs-yield | 0 | 0 | 142 / 142 / 142 | Unavailable |
| stock-vs-wait | 0 | 0 | 142 / 142 / 142 | Unavailable |
| frozen-vs-yield | 0 | 0 | 142 / 142 / 142 | 0 |
| yield-vs-wait | 0 | 0 | 142 / 142 / 142 | 0 |

The fixture comparisons include all retained changes and classify residual paths individually. The recorded histories include first attempts, subsequent reports and final verdicts. The scheduled arms additionally trace each native method, attempt and transport replay. [All comparisons and counters](results.json) · [Retained fixture and per-case differences](comparisons.zip) · [Yield arm](yield.zip) · [Timed wait arm](wait.zip)

Reproduce the focused experiment first, then run the following command using the same evidence root and harness.

```powershell
python -B tools/slang-test-cpp-review/external_wait_ci.py "$out/stock-ports-default-core-sweep" "$out/stock-ports" "$out/rollout-corrections" $harness
```
