# Rust slang-test runner design

The trial replaces the coordinator. Slang's native compiler, render tools, unit plugins and LLVM FileCheck still perform the same underlying work. C++ remains the production test gate while the two coordinators run side by side.

```mermaid
flowchart TD
    I[CLI, source files, skip and expectation lists] --> D[Discover directives, expand target routes, select cases]
    U[Native unit registries] --> M[Case manifest]
    D --> M
    M --> S[Schedule ordered file groups, then unit cases]
    S --> W[Native test-server workers]
    W --> T[slangc, render-test, reflection tool or unit plugin]
    T --> R[Tool exit, diagnostics, output files and buffer readbacks]
    R --> V[Rust checks expectations, transcripts, FileCheck and readbacks]
    V --> F[Attempt and final verdict ledger]
    V --> Q[Eligible deferred retry]
    Q --> W
    F --> E[Console summary and process exit]
```

**Discovery.** The coordinator sorts candidate paths and splits them into contiguous groups. Reader threads parse and select the files independently, up to the test-worker limit and the CPU parallelism available to the process. The coordinator joins the groups in path order, appends the native unit registries, checks for duplicate IDs and writes the manifest. Native test execution begins after discovery and capability probing.

**Scheduling.** Each worker owns a native server. Directives from one source file execute together in source order so later steps can consume earlier outputs. Unit tests run in a separate phase. Persistent mode keeps workers across file groups. Bounded mode recycles at file boundaries and can limit CPU and GPU requests independently within the overall worker count. The optional history order uses a prior eight-worker run to estimate CPU-class and GPU-class work for each file. It schedules expensive files early and interleaves the two classes. The default-suite experiment keeps every file on its original side of the neural directory and preserves native unit order.

**Recovery.** A lost worker can replay its current request on a fresh process. Transport replay and an outer test retry have separate events. The ledger records case IDs, dispatches, worker lifecycle, attempts and final dispositions. The harness checks descendants using Windows Job Objects or Linux cgroups. A standalone Linux coordinator killed during a fault test left a synthetic worker and child alive.

**Cross-file outputs.** Five explicit compiler output paths in the full Windows trace were named by two different files each. Both 16-worker history-order runs had DXIL and SPIR-V requests in flight together for `tests/library/export-library-generics.slang-module`. Each source file then imports that module in its next directive. All four overlapping producer cases across those runs passed, and the ledger does not identify which bytes each import consumed. File affinity alone cannot protect this sequence. A production scheduler would need distinct artifact locations or exclusive access covering each producer and its dependent consumer. The same traces also contain overlapping requests for `tests/library/linked.spirv`. The latter overlap occurred in one original-order run at eight workers as well. [Trace audit](../trial/shared_outputs.py)

Three failures from the 16-worker Windows runs were replayed by sending the recorded compiler requests directly to fresh native workers. A version query succeeded as the control. The generated diagnostics case `52002-pass-through-compiler-not-found` and the Torch case `torch-ordinary-entry-with-param-has-nothing-to-bind` both terminated the worker with Windows access violation `0xc0000005` before it sent a reply. In the full generated run both coordinators marked the former failed and the latter expected-failure. The Torch ledger therefore records a real worker crash even though the expectation matched. In the default suite, `gh-11858-malformed-utf8` produced a framed reply containing an unpaired surrogate and exited normally in the direct replay. Stock C++ passed that test. The Rust coordinator rejected the reply and failed it. These cases distinguish native crashes from a runner decoding discrepancy.

In the six-case bounded-batch control, a native worker died on its third request. Rust replayed that case, preserved the two completed cases and produced exactly one final record for each of the six. Repeating the seed reproduced the same replay. Changing the seed moved the replay to the new third case. A deliberately wrong expectation on the replay produced a failing exit. Killing every fresh worker on its first request produced six failures and a failing exit with outer retries disabled.

**Compatibility.** Established compute prefix comparisons remain in use. Unsupported handlers emit an explicit gap and fail the run. The local selector defaults to C++ and can switch back to that binary using the same fixture and native tool directories.

The 16-worker default runs illustrate two reasons that passing GPU and CPU readbacks can differ byte-for-byte. In `warped-sampling-1d.slang`, the CUDA, GLSL and Vulkan dumps differed only at two floating-point values. All six pairs of values matched the ranges written in the fixture's FileCheck patterns. In `legalize-defuse-no-zero-init.slang.5 (cpu)`, the four checked values were 0, 1, 2 and 3 in both dumps. A later unchecked value differed. Both runners passed these cases. An exact whole-buffer migration has to preserve these explicit contracts. [Floating-point patterns](../../../tests/autodiff/was/warped-sampling-1d.slang) · [Four-value check](../../../tests/bugs/legalize-defuse-no-zero-init.slang)

## What the C++ suite exercises

![Native Slang test flow from fixture directives and registered units through process selection, compiler or device work, result checking and final reporting](native-suite-flow.png)

A single fixture can exercise several output targets, compare diagnostics at source locations, inspect generated code and run the compiled program on real devices. Registered units can directly exercise the compiler API or driver behavior. This breadth makes the suite valuable for catching backend-specific regressions. It also makes the available tools, adapter and exact set of case IDs necessary context for comparing pass counts or runtimes.

The checker determines which changes a passing test would detect. In a separate audit of 4,228 fresh passing golden-buffer cases, 4,122 already had equal expected and actual lengths. Another 106 passes across 20 directives in 17 fixtures depended on ignoring surplus readback lines. A zero-length reference can accept any output under that rule. The inventory identifies the affected directives, the observed suffixes, deliberate prefix checks and a tested migration path to an explicit prefix option. This runner trial retains the current policy. [Compute checker evidence and proposed migration](buffer-inventory.md)

[Implementation and reproduction commands](../README.md) · [Measured results and utilization](comparison.md)
