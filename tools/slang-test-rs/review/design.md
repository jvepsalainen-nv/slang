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

**Compatibility.** Established compute prefix comparisons remain in use. Unsupported handlers emit an explicit gap and fail the run. The local selector defaults to C++ and can switch back to that binary using the same fixture and native tool directories.

[Implementation and reproduction commands](../README.md) · [Measured results and utilization](comparison.md)
