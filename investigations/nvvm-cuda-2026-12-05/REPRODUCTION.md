# Six-workload NVVM investigation

This is a local investigation on branch `investigation/nvvm-comparison`. It does not change the compiler-comparison suite (`perf/compiler-comparison`, commit `b77fd63e4`) or publish results anywhere.

## Reproduce the measurements

From `C:/Users/jvepsalainen/github/jvepsalainen-nv/slang-nvvm-comparison`:

```powershell
python -X utf8 build/investigation/run.py --smoke --cases loops_8
python -X utf8 build/investigation/run.py
python -X utf8 build/investigation/report.py
```

The runner uses the built artifacts under this directory and creates a new immutable attempt under `runs/`. The report selects the latest full attempt for each case, including failed attempts. Smoke observations are retained but are not used in performance charts. `--cases` selects existing cases; `--batch-scale` explicitly changes all three implementations' batch size for selected cases. Do not compare benchmark timings while another build or benchmark is running.

Open `report/index.html` in a browser. Raw JSON, compiled PTX and logs remain under each attempt. `harness/shaders/` contains the exact copied authored shader files, verified against `shader-hashes.json`; no shader generation or workload edits were used.

## What is compared

- Slang NVVM and Slang NVRTC use the same Release compiler DLL from prototype commit `e627c299d391ec4d7e765b6be30686eeea4a4155` (version string `2026.18.3-445-ge627c299d`). This is not a comparison of NVVM against a different Slang release.
- The native harness explicitly sets target option `EmitCUDAMethod` to NVVM or NVRTC. The CUDA reference calls NVRTC directly on its authored CUDA C++ source.
- All paths use SM89, FP32/default math, FMA contraction allowed, preserved denormals, precise division/square root, and maximum device optimization. Both NVRTC paths use C++17 and suppressed warnings. The default inline Slang prelude does not activate the include-based PCH path.
- CUDA NVRTC and builtins are the installed 13.0.48 binaries. libNVVM and matching libdevice come from NVIDIA's checksum-verified 13.0.48 Windows redistribution, staged privately under `cuda/`. `cuda-redistrib.json` records its published digest. Nothing was installed globally.
- The LLVM14.0.6 provider is built from the same prototype checkout, using static LLVM components at `f28c006a5895fc0e329fe15fead81e37457cb1d1`. The selected libNVVM reports support for NVVM IR2.0, matching the compatibility text IR emitted by this prototype.
- RHI is pinned to `b856e6350ea09f63a16a6c7497faa1d741fdd735`. It executes the measured PTX with common reflection, bindings and dispatch dimensions. A private one-entry cache must be hit; fallback compilation is rejected. Every output is checked against an independent CPU calculation before and after timing.

## Timing and checks

Cold API includes compiler DLL loading, global initialization, a fresh compilation request, output copying and request cleanup. Warm API retains global compiler context after two warmups but creates fresh requests. API time is included in command/service wall time; these numbers must not be added. OS caches are not flushed. GPU timings exclude compilation, driver JIT, pipeline setup, uploads and validation, and report serialized-batch time divided by dispatch count.

Full collection rotates all three implementations through three rounds. Each round measures five cold API and five warm API compilations per implementation, plus ten GPU samples. Cold/warm binary hashes must agree within an implementation. PTX must target SM89. The GPU gate requires a median batch of at least20ms and pooled relative MAD at most5%. Failure/unstable outcomes remain explicit.

The separate profiling executable contains lifecycle clocks; the lean executable does not. Three cold and three warm instrumented samples per implementation verify actual compiler/downstream/provider DLL paths and output hashes. Their exclusive slices must sum to their own API totals. They are separate observations from lean comparisons, not additional costs. The code-generation boundary includes shared/backend Slang work, downstream compilation, and any lazy vendor/provider initialization.

Both CLI and API missing-provider controls reject NVVM with E52016 and produce no PTX. The API NVRTC control succeeds with the same missing-provider environment. Evidence is in `missing-provider.log` and `api-negative/`. The successful CLI control is `cli-smoke.ptx`.

## Builds and evidence

Slang was built with VS2026/MSVC19.51 in Release, embedded core module enabled and IR allocation debugging disabled. CPU LLVM, tests, RHI, GFX, examples and replayer were disabled in the compiler build. Native configure/build logs are `../configure-compiler.log` and `../build-compiler.log`.

The provider was built using:

```powershell
python -X utf8 extras/build-nvvm-provider.py --llvm-source build/deps/llvm-project/llvm --build-dir build/nvvm-provider --jobs 8
```

Provider log: `../build-provider.log`. The private package stages the compiler DLL, GLSL module, slangc, compiler import library, public headers and prelude headers; the latter were initially omitted and caused the retained first harness build failure. Staging those normal package headers fixed it; no production compiler or RHI source was modified.

`harness/native/compile.cpp` is a local copy of the suite driver, changed only to add explicit route selection and provider/downstream identity reporting in the separate profile build. `harness/native/runtime.cpp` and its cache helper are unchanged. `harness/CMakeLists.txt`, `harness-build/CMakeCache.txt`, `configure-harness.log`, and both harness build logs preserve the build configuration. The runtime binary is linked against the same staged prototype compiler. Source, binary and dependency hashes are retained in every full observation.

This experiment does not qualify NVVM generally or claim GPU wins from compile-time improvements. It checks these six workloads on this RTX4090/driver610.88 configuration only.

## Completed results

All 18 combinations passed correctness and the timing gate. The displayed observations contain 540 lean compiler samples, 540 GPU samples, and 108 separate instrumented profiles. `audit.py` independently checks sample counts, phase totals, sources, binaries and timing gates; `audit.json` records its output.

Material-32 initially had 5.14% NVVM GPU relative MAD at batch512. A full matched repeat (`python -X utf8 build/investigation/run.py --cases material_32 --batch-scale 4`) uses batch2048 for every path and passes. The report uses that repeat for material-32 and retains the original attempt.

NVVM improves warm API compilation on five of six workloads (about1.7–2.5x), but registers-48 regresses to245.1ms versus37.1ms via NVRTC. Cold NVVM API compilation is slower on all six. GPU times are similar between the Slang routes; material-32 runs about19% faster through either Slang route than the equivalent authored CUDA reference. This is not a comparison against a separately hand-optimized CUDA implementation.
