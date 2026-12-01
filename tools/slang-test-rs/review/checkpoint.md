# Rust trial checkpoint

The Rust production trial paused on 1 December 2026 when work shifted to the C++ prototype. Stock C++ remains the test gate. Completed trials, versioned reproduction tools and the measured executables remain available independently of further C++ development.

| Windows suite | Workers | Completed paired rounds | C++ median elapsed (s) | Persistent Rust median elapsed (s) | Median paired elapsed change |
|---|---:|---:|---:|---:|---:|
| Default and units | 8 | 3 | 420.10 | 370.94 | −11.7% |
| Generated and units | 4 | 3 | 141.06 | 130.07 | −7.8% |

These are frozen persistent-worker results with serial discovery. The repaired four-worker generated replay separately matched all 6,880 first and final verdicts. Its eight-worker default replay omitted 71 native IDs, added 25 and differed on 143 shared final verdicts. The optimized parallel-reader executable was built and its experiment protocol was frozen. Its full timing comparisons were outstanding when the trial paused. The utilization charts in the comparison document describe the serial reader. [Comparisons and charts](comparison.md)

The native directory-sharing control completed 12 paired trials per condition. In the concurrent shared-directory condition, five `replayContextMirrorFileCreation` workers exited with access violation `0xc0000005` and six `replayContextLoadLatestReplay` invocations returned a unit failure. All 24 invocations in each of the sequential-shared and parallel-isolated conditions passed. The checkpoint source adds file-group exclusion for shared explicit outputs and the three units using the replay directory. Two Release unit tests passed for lock ownership and isolation. The full timing runs predate that change.

The local evidence audit had 41 of 62 checks complete at the checkpoint. Outstanding items include further workstation repetitions, the equal GPU-cap pair, selector verification and the optimized 4/8/16-worker comparisons. The calibration of the original custom C++ GPU-cap binary crashed. Its short elapsed time is excluded from runner comparisons. Preserve the retained raw evidence and hashes when restarting work. The original Slang fixture revision is `783706505ad5635cde24d2f59e6f393bc52d4e95`. The candidate used by the matched Windows series is `99cc0732a`.
