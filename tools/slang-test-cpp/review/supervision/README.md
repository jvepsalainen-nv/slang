# Worker supervision and fixture isolation

The frozen Windows and Linux executables each passed 54 public-CLI controls. Each platform ran 18 fault scenarios with order seeds 17, 17 and 31. Every checked PID was gone at the cleanup deadline. Each selected ID had exactly one final disposition, including externally recorded cancellations when forced coordinator death prevented further writes. These are fault-injection runs. The full-suite trials use the production native server. [Windows ledger](windows.json) · [Linux ledger](linux.json)

| Injection | Checked outcome |
|---|---|
| Missing worker, repeated crash, malformed/truncated/oversized frame, wrong ID, unsolicited stdout | A fresh-generation replay was attempted once. The second failure made the process fail. |
| Crash after three successful calls, including a descendant retaining the parent's stdout pipe | The loss affected one in-flight request. It replayed once, and the previous acknowledgements stayed committed. |
| Full pipe during a large request or a hung reply | The recorded failure identified the write or read stage. The deadline ended the attempt and the process returned failure. |
| Flooded stderr, fully isolated mode, intentional expected failure or skip | Output drained, one server was launched per request in isolated mode, and the intentional verdicts survived reporting. |
| Cancellation with a retry pending | The trace included the pending retry and every selected ID was accounted for. |
| Server lost after its reply was acknowledged | Remaining work continued on a fresh generation. The acknowledged request ran once. |
| Forced coordinator death | The external injector observed a live native-protocol worker and its long-lived child before killing the parent. It checked the PIDs and wrote unresolved case IDs to the external cancellation ledger. |

Two defects appeared before the frozen candidate. An early Windows build crashed before dispatch while touching thread-local artifact state. The coordinator now constructs the owning context on the worker thread and uses a trivial thread-local pointer. The forced-death test also verifies that the injection reached a live worker and descendant. After that fix, an orphan holding stdout caused the coordinator to classify worker exit 37 as a read deadline. Windows now waits on both overlapped I/O completion and the peer process handle. In the corrected run the fourth request reported exit 37, retained the third acknowledged case, and passed after one fresh-generation replay.

## Real native replay units and rollback

Across 12 repetitions, all three replay-directory units passed when run sequentially in a shared working directory. They also passed in a three-slot coordinator sharing one directory. The trace showed zero overlap between protected admissions. Three independent coordinators using distinct directories overlapped in all 12 repetitions, and all 36 unit invocations passed. Intervals use UTC anchor plus monotonic offset for each coordinator. [Replay admission ledger](replay-directory.json)

Both stock and the prototype passed the native UTF-8 unit and failed a deliberately wrong SPIR-V FileCheck expectation. The rollback reused the same working directory and source-file hash. Two additional injections sent successful RPC replies while leaving a declared compiler output missing or stale. Both exited 1 and emitted an output error. [Rollback and freshness evidence](rollback-and-freshness.json)

A separate positive control used two independent coordinators and synchronized the two real native replay calls immediately after a warm-up RPC. With distinct directories all 24 first requests passed. With a shared directory, 15 first requests passed, five returned native test failures and four lost the native worker. All four lost requests recovered on transport replay. The per-request ledger exposes these failures even where the final process exit was zero. This control deliberately bypasses the scheduler’s directory reservation by using two coordinators on one fixture. [Synchronized native responses](unsafe-overlap.json)

## Shutdown after the final acknowledgement

The first frozen coordinator returned success both when the worker emitted unsolicited stdout after its final acknowledgement and when it exited 37 during shutdown. The scored Windows build now preserves the acknowledged test result, fails the run for either infrastructure error, and enforces a deadline on orderly shutdown. The expanded public CLI suite passed 63/63 on Windows. The three new cases cover late output, abnormal shutdown and a hang after the last reply. [Original false passes](shutdown/shutdown-probes-frozen.json) · [Windows controls](shutdown/v2-faults-windows.json)

The corresponding Linux run initially reported 25 discrepancies in 63 controls. Its guardian received a parent-death signal when the thread that launched it exited, even while the coordinator process was still alive. The corrected guardian watches the coordinator process through a pidfd with a parent-PID polling fallback. All 63 controls then passed, including coordinator death and orphan cleanup. [Intermediate failures](shutdown/v2-faults-linux.json) · [Corrected Linux controls](shutdown/v2-faults-linux-fixed.json) · [Raw bundles](shutdown/index.json)

The final candidate drains shutdown output to EOF under one deadline and retains at most 256 bytes for diagnostics. A healthy worker taking three seconds to exit passed. A worker writing 262,144 unsolicited bytes was fully drained, failed the run, and retained exactly 256 diagnostic bytes. The cap for full-suite retirement is 30 seconds; a shorter configured RPC timeout also bounds retirement. All 69 public CLI controls passed on each platform with zero surviving recorded PIDs. [Final Windows ledger](final/windows.json) · [Final Linux ledger](final/linux.json) · [Raw control archives](final/index.json)

## Linux descendants that start a new session

A further test had the worker's child call `setsid()` before killing the coordinator. With the original Linux executable, the worker died but the child survived outside its process group. An independent subreaper recorded that same PID and killed it after observing the cleanup failure. This case extends the original 69 controls, which covered descendants in the worker's group. [Before-fix observation](linux-detached/v3-linux-detached-before.json)

The revised Linux guardian enumerates its own adopted children after worker loss, kills them and reaps until the kernel reports that it has no children. With seeds 17, 18 and 31, the detached child disappeared without assistance from the independent auditor. The revised executable also passed the full 69-control suite. The Windows matrix continues to use its original frozen binary. [After-fix observations](linux-detached/v3-linux-detached-after.json) · [Repeated control suite](linux-detached/v3-linux-adopted-controls.json) · [Binaries and raw evidence](linux-detached/index.json) · [Public-CLI reproduction](../../../slang-test-cpp-review/detached_control.py)
