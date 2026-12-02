# Where runner work can shorten Slang CI

The three Windows Debug test jobs consumed **109–118 runner-minutes per sampled workflow**, over half of all time in ordinary `Test Slang` steps. They are the first target for reducing runner usage. The last direct dependency of `check-ci` was the Windows ARM64 Debug CPU job in one run and Linux sanitizer in two. A change to the Windows x64 CPU job alone would have left the gate time unchanged in all three runs. [Test steps, timestamps, runner labels and job links](ci-step-times.json) · [Gate dependencies and timing model](gate-path.json)

## What CI runs

| CI configuration | Current test servers | Observed median test-step time | Implication |
|---|---:|---:|---|
| Windows Debug CPU, hosted ARM64 / x64 | 8 / 8 | 39.6 / 39.2 min | Both public VM labels have four CPUs and 16 GB of RAM. Compare four and eight servers using unchanged Debug binaries and the CI CPU filter. |
| Windows Debug / Release x64 T4 | 8 / 8 | 34.2 / 10.6 min | Preserve the GPU pass and the separate T4-only CPU-labelled test. Confirm the live VM capacity before choosing a cap. |
| Windows Release CPU, x64 / ARM64 | 8 / 8 | 4.2 / 3.9 min | A representative short-job control for Windows transport and CPU-tier coverage. |
| Linux x64 Debug / Release CPU | 4 / 4 | 3.3 / 3.1 min | Four workers on the public four-CPU runner. The Windows pipe change does not apply on Linux. |
| Linux ARM64 Debug / Release CPU | 8 / 8 | 3.0 / 2.7 min | The reusable workflow supplies eight servers on the public four-CPU ARM runner. Measure queueing, memory and elapsed time before changing this short job. |
| macOS ARM64 Debug / Release | 3 / 3 | 10.7 / 11.5 min | The hosted runner provides three M1 CPUs and 7 GB of RAM. Preserve Metal coverage. |
| Linux T4 Debug / Release | 8 / 8 | 14.1 / 14.0 min | The GPU-only selection excludes SM80-specific tests and runs a separate T4-only pass. |
| Linux SM80+ Debug / Release | 8 / 8 | 10.7 / 6.2 min | The inclusion list selects a narrow GPU capability cohort. These jobs run outside the direct `check-ci` dependencies in the inspected workflow. |

These are medians of first-attempt step durations from three successful pull-request or merge-group workflows. The sample selected the most recent three completed runs at collection time with at least twelve successful `Test Slang` steps. Job timelines include links to individual steps. The local fixture is pinned at `783706505`. At upstream `58de4a3cc`, the ordinary runner invocations and server counts match those of the pinned workflows. Whole-job times also include setup, artifact downloads, independent tests and cleanup. GitHub's published CPU counts describe virtual machines; the local sweeps used distinct physical cores. The Windows T4 Packer recipe requests four vCPUs and its README describes eight. The live instance template determines the actual allocation. [Upstream CI matrix](https://github.com/shader-slang/slang/blob/58de4a3cc2d5f35ef8c10436842c7df93a3740fd/.github/workflows/ci.yml) · [Resolved selection logic](https://github.com/shader-slang/slang/blob/58de4a3cc2d5f35ef8c10436842c7df93a3740fd/.github/workflows/ci-slang-test.yml) · [GPU container selection](https://github.com/shader-slang/slang/blob/58de4a3cc2d5f35ef8c10436842c7df93a3740fd/.github/workflows/ci-slang-test-container.yml) · [Hosted runner specifications](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) · [Windows T4 template](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/extras/scaler/packer/windows-gpu-runner.pkr.hcl#L139-L145)

## What changes PR wait time

The following counterfactual shortens only the named test steps by 20%. It holds all other durations, start times and runner availability fixed and recalculates the latest finish among successful direct dependencies of `check-ci`. The branch protection configuration and queue behavior are outside this model.

| Workflow | Last direct dependency | Windows Debug steps only | Sanitizer test step only |
|---|---|---:|---:|
| [46740706653](https://github.com/shader-slang/slang/actions/runs/46740706653) | Linux sanitizer | 0 s | 325 s |
| [46720410041](https://github.com/shader-slang/slang/actions/runs/46720410041) | Windows Debug ARM64 CPU | 475 s | 0 s |
| [46471740928](https://github.com/shader-slang/slang/actions/runs/46471740928) | Linux sanitizer | 0 s | 255 s |

The two gating sanitizer jobs spent **27.1 and 21.3 min** in the sanitizer test step. Their instrumented builds took **6.0 and 57.6 min**. This lane currently uses two servers. A two-versus-four-server comparison should use the same ASan build, preserve the native child-process boundary and compare sanitizer findings, reports, peak resident memory and total step time. A cache-hit investigation of the long build is a separate opportunity. It could save more than runner tuning in that sample. [Sanitizer and nightly step records](sanitizer-and-nightly.json) · [Sanitizer workflow](https://github.com/shader-slang/slang/blob/58de4a3cc2d5f35ef8c10436842c7df93a3740fd/.github/workflows/ci-slang-sanitizer.yml)

The generated suite runs nightly on Linux at four servers. In the three most recent scheduled runs, its test step took **241–260 s** and building the four requested tools took **2,005–2,528 s**. All three jobs reported failure. Reducing the test step by 20% would save about **48–52 s** each. For shorter nightlies, first check whether an existing Release artifact for the identical revision, compiler, flags and required targets can replace the build, with the current source build as fallback. Retain the expected-failure and unexpectedly-passing checks. The workstation's Windows generated-suite speedup cannot establish the Linux nightly saving. [Nightly workflow](https://github.com/shader-slang/slang/blob/58de4a3cc2d5f35ef8c10436842c7df93a3740fd/.github/workflows/nightly-slang-test.yml) · [Observed nightly timings](sanitizer-and-nightly.json)
