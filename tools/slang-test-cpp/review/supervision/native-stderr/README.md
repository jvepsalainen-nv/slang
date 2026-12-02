# Preserving direct native stderr

The native renderer reports a denied output write on its process stderr. Its JSON-RPC response can contain a valid tool failure and an empty diagnostic string. The scored coordinator kept a bounded copy of stderr for worker and transport faults. On an ordinary tool failure it reported the verdict and dropped that native message. [Reproduction on the scored build](../../outputs/denied-write/README.md)

The supplemental coordinator emits a worker's pending stderr after an exchange and again during shutdown. A record carries the native PID, a diagnostic excerpt and the number of earlier bytes omitted. Each emission retains at most the last 4,096 source bytes. Because a worker can write after acknowledging a request, the record names the worker and leaves the case unattributed. The native JSON-RPC frames and the reported case verdicts keep their existing formats. [Coordinator and pipe changes](https://github.com/jvepsalainen-nv/slang/commit/740d00575) · [Native fixture control driver](../../../denied_output_control.py)

## Native renderer on Windows

Both stock and the supplemental executable ran the LLVM, CPU and CUDA variants of `gh-7522` against each file condition. The supplemental Windows binary has SHA-256 `fefbfaa18902d4bc973c2570f9a6dec91b1ceb2dc3191fec8877b9f96443d16e`. Every run ended with zero surviving descendants. [Commands, source and binary hashes, exact messages and retained bytes](native-controls.json)

| LLVM output before execution | LLVM verdict on both | Exit on both | Retained bytes | Direct native error |
|---|---|---:|---|---|
| Writable | Pass | 0 | `31 0a 31 0a` | None |
| Empty, locked against writes | Fail | 1 | Empty | Both reported errno 13 and the LLVM output path |
| Passing bytes, locked against writes | Fail | 1 | `31 0a 31 0a` | Both reported errno 13 and the LLVM output path |

CPU and CUDA passed in all six runs. Both locked-file failures on the corrected coordinator preserved the complete message with zero omitted bytes. The scored Windows build lost the diagnostic in both cases. The primary timing results use that scored executable. [Earlier controlled failures](../../outputs/denied-write/controls.json)
