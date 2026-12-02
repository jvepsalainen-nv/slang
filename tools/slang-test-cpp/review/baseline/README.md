# Stock baseline on eight physical cores

Both unfiltered runs used the pinned Windows Release coordinator, normal outer retries, an RPC timeout of 120 seconds, and eight persistent native workers. The job affinity mask was 0xc03c03. Windows reported eight distinct performance cores with efficiency class 1. The processes shared the OS and driver caches. Each invocation received a fresh fixture tree. The generated run supplied its own expected-failure list and included both native unit registries.

| Suite | Unique IDs | Passed | Failed | Expected failures | Ignored | Parent seconds | Mean CPU cores | Peak job commit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Default | 21,892 | 20,647 | 233 | 0 | 1,012 | 418.75 | 5.29 | 41.77 GiB |
| Generated | 6,880 | 6,603 | 192 | 67 | 18 | 78.40 | 4.43 | 13.77 GiB |

Both coordinators exited 1. Both jobs retained one Visual Studio PDB server, mspdbsrv.exe, after a 15-second grace period. The supervisor terminated each remaining job and verified zero active processes. The default observer used 13.27 CPU-seconds and the generated observer used 0.64 CPU-seconds. Observer CPU and the effect of sampling on parent elapsed time are distinct measurements.

The compressed case ledgers retain native pending-retry reports. Every ID had exactly one final console verdict. The compressed raw console logs, worker memory and GPU samples, and 250 ms process-tree CPU and worker snapshots are beside each ledger. Each protocol records the binary digests, sampler digests, topology, UTC supervisor launch time, and exact runner arguments.

## Reproduction on the trial workstation

Use Python 3.11 or later. The source checkout must be at 783706505ad5635cde24d2f59e6f393bc52d4e95 with initialized external dependencies. The measurement harness is in the saved Rust review checkout under tools/slang-test-rs/trial. The read-only harness supplies the named workstation mutex and the common Windows Job Object sampler. The stock executable SHA-256 is dfd2c582ec5cebd9d65ae15d7cffc1533790879182e4cf9c2c993fc7f7b62dcf. From the C++ review checkout, run the following PowerShell with a new output directory for each invocation.

```powershell
$distribution = Join-Path $env:TEMP 'slang-suite-study-febf6319fcac45ccb72a8a02ee24d532/ci/Release/bin'
foreach ($suite in 'default', 'generated') {
    $out = "../output/cpp-runner/reproduction/$suite"
    python -B tools/slang-test-cpp-review/measure.py --source ../slang --bin $distribution --harness ../slang-rust-trial/tools/slang-test-rs/trial --suite $suite --workers 8 --out $out
    python -B tools/slang-test-cpp-review/ledger.py $out
}
```
