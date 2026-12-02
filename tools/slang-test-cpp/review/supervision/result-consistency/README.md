# Conflicting results in a native worker reply

The native server returns both a Slang result and the tool exit code derived from it. Both the unit-test path and the tool path use `TestToolUtil::getReturnCode` for that conversion. A reply containing `SLANG_FAIL` (−2147467259) and exit code 0 therefore contradicts the native server contract. [Unit replies](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/test-server/test-server-main.cpp#L584-L597) · [Tool replies](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/tools/test-server/test-server-main.cpp#L660-L665)

The scored Windows coordinator checked that each field fit a signed 32-bit integer, then accepted the reported exit code. A worker double sent the contradictory pair for a real selected unit. The coordinator acknowledged request 1, reported a pass and exited 0. Reporting exit code 4 alongside the same Slang failure produced a skip. The Linux coordinator containing the earlier sidecar correction exhibited the same behavior. These were deliberately invalid replies injected through the public runner CLI. [Sent results, acknowledgements and final dispositions](observations.json)

The supplemental coordinator validates the pair using the native conversion before acknowledging a request. The controls used seeds 17, 17 and 31 on each operating system. Each row describes three repetitions per platform. [Coordinator change and fault injections](https://github.com/jvepsalainen-nv/slang/commit/e2882c9accdf9b56eb0b7e9665561f75ed40e11f)

| Worker replies | Earlier coordinator | Corrected coordinator |
|---|---|---|
| Slang failure and exit code 0 every time | Accepted the first reply as a pass | Rejected both replies on separate worker generations and failed the case |
| Slang failure and exit code 4 every time | Accepted the first reply as a skip | Rejected both replies on separate worker generations and failed the case |
| Slang failure and exit code 0 once, then a valid success | Passed on the first contradictory reply | Replayed once on a fresh worker and passed on its valid reply |

The corrected executable passed all 78 supervision checks on Windows and all 78 on Linux. The Linux executable also passed three forced-parent-death tests with a detached descendant. All checks reported zero surviving processes. The primary timing matrix used the frozen Windows executable. [Supervision driver](../../../../slang-test-cpp-review/faults.py) · [Detached descendant control](../../../../slang-test-cpp-review/detached_control.py)

To reproduce the three injections, provide the installed coordinator and a fresh output directory. Each control saves the exact reply sent, the coordinator's event stream and the final console output.

```powershell
python -B tools/slang-test-cpp-review/faults.py $exe $out --modes contradictory-pass contradictory-skip contradictory-once
```

## Windows full-suite validation

The supplemental Windows build ran both complete suites with the production native workers on eight physical cores. The coordinator observed zero conflicting native replies. All 21,892 default and 6,880 generated final verdicts matched the first scored stock run for each suite. Generated also matched every first attempt and retry. On default, stock retried `SlangcSeparateDebugInfoOutput` and passed, while this coordinator passed it on its first attempt. Both suite processes exited 1 for the native test failures and left zero descendants after cleanup. These supplemental runs are outside the five-pair timing experiment. [Per-suite counts, executable identity and cleanup](full-summary.json)

The review archive includes the raw Windows runs for both full suites, including case ledgers, direct worker events, commands and process-tree measurements. The four fault archives preserve the actual requests and acknowledgements from the injected cases. The archive index identifies both binary revisions and records a SHA-256 digest for every bundle. [Full default run](windows-full-default.zip) · [Full generated run](windows-full-generated.zip) · [Windows before](windows-frozen.zip) · [Windows after](windows-corrected.zip) · [Linux before](linux-before.zip) · [Linux after](linux-corrected.zip) · [Linux detached descendants](linux-detached.zip) · [Archive index](index.json)
