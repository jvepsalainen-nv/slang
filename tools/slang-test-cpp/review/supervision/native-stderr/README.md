# Preserving direct native stderr

The native renderer reports a denied output write on its process stderr. Its JSON-RPC response can contain a valid tool failure and an empty diagnostic string. The scored coordinator kept a bounded copy of stderr for worker and transport faults. On an ordinary tool failure it reported the verdict and dropped that native message. [Reproduction on the scored build](../../outputs/denied-write/README.md)

The supplemental coordinator emits a worker's pending stderr after an exchange and again during shutdown. A record carries the native PID, a diagnostic excerpt and the number of earlier bytes omitted. Each emission retains at most the last 4,096 source bytes. Because a worker can write after acknowledging a request, the record names the worker and leaves the case unattributed. The native JSON-RPC frames and the reported case verdicts keep their existing formats. [Coordinator and pipe changes](https://github.com/jvepsalainen-nv/slang/commit/740d00575) · [Native fixture control driver](../../../../slang-test-cpp-review/denied_output_control.py)

## Native renderer on Windows

Both stock and the supplemental executable ran the LLVM, CPU and CUDA variants of `gh-7522` against each file condition. The supplemental Windows binary has SHA-256 `fefbfaa18902d4bc973c2570f9a6dec91b1ceb2dc3191fec8877b9f96443d16e`. Every run ended with zero surviving descendants. [Commands, source and binary hashes, exact messages and retained bytes](native-controls.json)

| LLVM output before execution | LLVM verdict on both | Exit on both | Retained bytes | Direct native error |
|---|---|---:|---|---|
| Writable | Pass | 0 | `31 0a 31 0a` | None |
| Empty, locked against writes | Fail | 1 | Empty | Both reported errno 13 and the LLVM output path |
| Passing bytes, locked against writes | Fail | 1 | `31 0a 31 0a` | Both reported errno 13 and the LLVM output path |

CPU and CUDA passed in all six runs. Both locked-file failures on the corrected coordinator preserved the complete message with zero omitted bytes. The scored Windows build lost the diagnostic in both cases. The primary timing results use that scored executable. [Earlier controlled failures](../../outputs/denied-write/controls.json)

## Supervision on Windows and Linux

Each platform ran three tests for direct stderr with seeds 17, 17 and 31. The previous builds lost diagnostics in all nine controls per platform. The corrected builds passed all 87 supervision controls per platform, including the nine direct-stderr controls. Both platforms preserved the five ordinary acknowledgements and their case messages, and the intentional tool failure kept its failing verdict and exit status. [Windows before](windows-before.zip) · [Windows after](windows-after.zip) · [Linux before](linux-before.zip) · [Linux after](linux-after.zip)

In the shutdown control the worker wrote 262,144 exclamation marks and a 23-byte diagnostic after acknowledging the case. Each of the six corrected runs preserved the final 4,096 bytes and reported 258,071 omitted bytes. The PID matched the worker that issued the acknowledgement. On Linux, three forced-parent-death controls also left zero detached descendants and required zero external cleanup. [Byte and acknowledgement ledger](observations.json) · [Detached descendant controls](detached.zip) · [Raw Windows native renderer controls](denied-write.zip)

Extract the matching executable into the pinned SDK's bin directory and restore Linux execution permission with `chmod +x slang-test-cpp` if needed. Run the following from the checkout with a fresh output directory to reproduce the direct-stderr injections. [Windows executable](windows-executable.zip) · [Linux executable](linux-executable.zip) · [Source and executable digests](index.json)

```powershell
python -B tools/slang-test-cpp-review/faults.py $exe $out --modes stderr-sequence stderr-failed stderr-burst-late
```

## Complete Windows suites

The corrected executable preserved every final verdict from the first eight-core stock run on each suite. Stock retried the debug-info unit on default. The corrected coordinator passed it on the first attempt. On generated, all attempt sequences matched. Both suites exited 1, every console case had a corresponding coordinator disposition, and the supervisor found zero remaining descendants. These runs validate diagnostics after the timing binary was frozen. [Per-suite counts, worker faults and archive digests](full-suites/summary.json)

| Suite | Cases | Native stderr records | Characters captured | Worker faults reading a reply | Shutdowns with unsolicited stdout |
|---|---:|---:|---:|---:|---:|
| Default | 21,892 | 132 | 83,703 | 0 | 2 |
| Generated | 6,880 | 11 | 3,947 | 4 | 2 |

All 143 stderr records identified a worker PID and parsed successfully, with zero omitted bytes. On generated, two cases each lost the original reply and the reply from a fresh worker on replay. The archives include the affected case IDs, console, case ledger, process events and cleanup results. [Default run](full-suites/default.zip) · [Generated run](full-suites/generated.zip)
