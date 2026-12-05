# NVVM CUDA performance investigation — 2026-12-05

This is a frozen results package for a separate, local investigation. It does not
change Slang, the focused compiler-comparison suite, or CI. Open the HTML files
locally in a browser to see the embedded graphs; no server or network is required.

## Reports

1. [Six-workload comparison](report/index.html): original cold/warm compilation,
   GPU timings, phase stacks and correctness/stability results.
2. [Registers-48 attribution](attribution/index.html): Slang stages versus vendor
   calls, unrolling controls and direct libNVVM replay.
3. [Cache correction and reduced IR cause](nvrtc-ir-comparison/index.html): the
   corrected compiler comparison and a two-index transformation with identical PTX.

**Read the cache correction before interpreting compile-time ratios.** The original
6.6x registers-48 gap mixed NVRTC persistent backend-cache hits with direct NVVM
compilation. Fresh processes do not empty that cache. The older data is retained,
labelled and linked to the correction; it is not silently rewritten.

## Main findings

All six authored workloads pass correctness on Slang NVVM, Slang NVRTC and the
CUDA reference. GPU performance is broadly similar between the Slang backends.
Both Slang paths run material-32 about 19% faster than the equivalent CUDA source;
that is not an NVVM-specific advantage or an optimized-CUDA comparison.

Matched registers-48 warm API medians, milliseconds:

| Path | Default cache behavior | Backend cache disabled |
| --- | ---: | ---: |
| Slang NVVM | 240.976 | 239.051 |
| Slang NVRTC | 36.706 | 96.830 |
| CUDA reference / NVRTC | 8.163 | 109.032 |

The corrected comparison includes 144 lean measurements with exact same-path
output hashes. A private empty-cache test and explicit `--no-cache` control
independently confirm NVRTC's persistent cache behavior.

About 99% of warm NVVM code-generation time is in `nvvmCompileProgram`. A reduced
IR change explicitly zero-extends two modulo-48 local-array indices to the 64-bit
pointer width before GEP. Direct vendor compilation drops **226.871 to 99.016 ms**,
with **byte-identical PTX in every measured replay**. Explicit sign extension does
not help. LLVM 14 `instcombine` supplies the useful form; a full optimization pass
pipeline is not necessary for this particular reduction.

The 99 ms figure is vendor-call time for diagnostic IR, not an implemented compiler
fix or a measured complete Slang API improvement. Indices are proven 0–47 here;
a future general fix must preserve signedness and pointer-index width. No blanket
zero extension, inbounds assumption or no-unroll policy is proposed.

NVRTC LTO export is opaque in this toolkit, so no textual comparison against its
private LLVM IR was obtained. Specific proprietary optimizer passes remain
unidentified. The evidence establishes the controlled Slang IR improvement.

## Configuration and provenance

- Slang prototype: `e627c299d391ec4d7e765b6be30686eeea4a4155`; both Slang routes use
  the same Release compiler. This is not a released Slang 2026.23 comparison.
- RTX 4090, driver 610.88, CUDA 13.0.48, SM89, maximum optimization/default math.
- LLVM 14.0.6 provider: LLVM revision `f28c006a5895fc0e329fe15fead81e37457cb1d1`.
- RHI: `b856e6350ea09f63a16a6c7497faa1d741fdd735`.
- Authored shader source origin: focused suite commit `b77fd63e4`.
- Full six-workload attempt: `ee0773cd154d`; matched material-32 repeat:
  `acdb4e958b26`, using batch 2048 after the original batch 512 narrowly missed
  the runtime-variability threshold. Smoke attempt is retained but excluded.

The six-workload display contains 540 lean compiler samples, 540 GPU samples and
108 separate instrumented profiles. Each GPU output is checked against an
independent CPU oracle before and after timing. API time is nested inside command
or service time; never add them. Phase stacks and lean comparisons are separate
observations. Raw JSON retains original absolute paths as measurement provenance.

## Contents and reproduction limits

The package includes self-contained raw result JSON, original authored shader
triples, measurement/report scripts, diagnostic logs, captured IR, generated PTX,
and the temporary instrumentation patch. Vendor/compiler DLLs, executables,
private caches, opaque LTO containers and build trees are deliberately omitted.
Small `.bin` files under attribution are generated textual PTX, not executables.

[Original collection notes](REPRODUCTION.md), [attribution commands](attribution/README.md),
and [cache/IR commands](nvrtc-ir-comparison/README.md) describe the original local
layout. For a full rerun, reconstruct those dependencies at the pinned revisions
and place this package under `<checkout>/build/investigation`; scripts intentionally
retain that layout and machine-specific dependency paths. Collection/audit scripts
requiring DLLs or original output files are not portable standalone tests.

The report generators can render from this exported package without the compiler
binaries. `evidence-manifest.json` records SHA256 for every exported artifact. The
recorded original absolute-path binary hashes remain evidence, not references to
files shipped in this package. The opaque NVRTC LTO bytes are not needed to render
or understand the report; their recorded sizes, hashes and disassembler failure
are retained.

## Follow-up, outside this results commit

1. Make compiler-cache policy explicit in the focused suite's configuration,
   result schema and history contract. Track uncached throughput separately from
   cache-hit latency; keep older default-cache observations distinct.
2. Implement and qualify index normalization in a separate investigation build,
   then rerun all six with matched cache policies and complete API boundaries.
3. Continue suite scheduling and slang-compile-perf publication separately.

This results branch is intentionally published without a pull request.
