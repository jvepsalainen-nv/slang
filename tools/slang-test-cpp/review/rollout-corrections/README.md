# Worker scheduling, framed output and Debug replay isolation

[Corrected Release and Debug CI selections against stock, runtime, utilization and rollout decision](ci-results.md)

On eight physical cores with eight servers, the saved default suite averaged 7.89 occupied slots and 6.39 cores across the median of five measurements. Reordering groups with their measured service times and existing phase barriers could save at most a median 4.76 s in a 347.35 s run. The corresponding generated-suite ceiling was 1.97 s in 54.37 s. The median share of unused core-seconds occurring with every slot assigned was 93.4% on default and 79.8% on generated. Reducing the time an assigned group spends waiting or repeating expensive work can improve both bounds. [Tables, assumptions and timelines](scheduling/README.md)

## Focused correctness checks

The SPIR-V validation failure path now sends the disassembly to the compiler diagnostic sink. It still reports the fatal validation diagnostic. The separate-debug unit sends its size, identifier and diagnostic messages to the native unit reporter. The reporter retains details for a failing unit and the passing unit returns the normal clean reply. The worker's protocol parser and strict shutdown handling still reject unexpected stdout.

On Windows, all twelve combinations of stock or prototype, Debug or Release, and three individual unit selections returned one pass, exit 0 and an empty process tree. Each direct native-worker control returned a successful framed response with the matching ID, zero leading or trailing stdout bytes and exit 0. The earlier isolated failing cases were `ValidateWithDownstreamCompiler` and `obfuscationWithSeparateDebug`. All 87 injected worker fault and control invocations matched the expected outcomes with zero surviving observed PIDs. [Original failure](../blocking-default/README.md) · [Raw protocol replies and coordinator runs](controls.zip) · [Supervisor fault injections](faults.zip)

Four concurrent Debug recorder sessions were forced to choose an existing timestamp. With the original official Debug compiler, the workers overwrote two pre-existing directories and produced zero fresh recordings. The corrected Debug compiler claimed four new directories, preserved all 3,000 sentinels, and matched every stream and index from the four isolated controls. Both corrected CI SDKs use this same compiler DLL in Debug. [Recording signatures and collision claims](debug-replay-collision.json) · [Compiler and module identities](build-provenance.zip)

## Cost of receiving a large reply

Five measured pairs followed one warm-up pair. A synchronous writer sent 7,314,465 wire bytes containing a roughly 7.31 MB binary body and a second frame. Both consumers decoded both frames with identical lengths and hashes. The readers used the same Windows pipe implementation and HTTP packet decoder.

| Median measurement | Stock shared reader | Revised shared reader |
|---|---:|---:|
| Nonempty reads | 7,144 | 118 |
| Largest requested read | 1 KiB | 64 KiB |
| Capacity increases | 7,144 | 14 |
| Live bytes retained across capacity increases | 26.13 GB | 8.38 MB |
| Writer blocked in synchronous write and close | 5.074 s | 0.0096 s |

The shared reader starts at 1 KiB, increases its read request as data accumulates and reserves storage geometrically. Buffer growth depends on bytes actually received. The native prototype coordinator already reads replies through its own Windows overlapped pipe implementation and reserves validated frame lengths. The microbenchmark establishes the cost in the shared Slang reader and the writer's backpressure. Its ratio measures one large reply and cannot predict whole-suite speedup. The protocol remains Content-Length-framed JSON-RPC throughout. [Raw rotated pairs](pipe-results.json) · [Fragmented input and EOF checks](pipe-fragment-controls.json) · [Build and reproduction](reproduction.md)
