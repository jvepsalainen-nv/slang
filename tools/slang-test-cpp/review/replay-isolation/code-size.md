# Runner source size

| Maintained C++ source and headers | Stock | Prototype |
|---|---:|---:|
| Native test driver, directive handling, options and reporting (24 files) | 14,421 | 14,611 |
| New coordinator and supervision (13 files, both platforms) | 0 | 2,329 |
| **Total physical lines** | **14,421** | **16,940** |

The prototype adds **2,519 lines (+17.5%)**. Its scheduling and admission logic is 451 lines. Worker protocol and recovery take 598 lines, and the OS-specific process implementations take another 760. The Windows executables measured 1,860,096 bytes for stock and 2,042,368 bytes for the prototype (+9.8%). The PE section headers report 1,414,511 and 1,569,692 bytes of executable text respectively (+11.0%, using virtual size before file alignment). Compiler and linker configurations can affect both measurements.

The prototype keeps the native test commands, expectation checking, target synthesis, skip policy, retries and console reporting. Stock's 8,475-line main translation unit contains all of these. The contiguous directory walk, parallel loop and file dispatch occupy about 180 lines of it. Removing those functions alone would recover about 7% of the 2,519-line increase. Further reductions need an inventory of supported behavior and callers, particularly the other spawn modes and native meta-tests. Getting below the stock source total would require eliminating at least 2,520 net lines from the current prototype.

Counts include comments and blank lines in the immediate directories. Use `git ls-tree` and `git show` at the two recorded revisions to reproduce each per-file count. Both totals exclude shared compiler, test-server, test binaries and libraries, build scripts and Python measurement code. Including the unchanged native test-server adds 1,005 lines to each side, bringing the totals to 15,426 and 17,945. The comparison measures source maintenance across Windows and Linux. A linked executable includes one platform implementation. The replay change lives in the shared compiler library and is outside both runner totals. [Per-file counts, commits and binary sizes](code-size.json)
