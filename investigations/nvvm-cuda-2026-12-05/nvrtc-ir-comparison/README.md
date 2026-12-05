# NVRTC / NVVM IR and cache investigation

Separate from suite development. Pinned prototype e627c299d391ec4d7e765b6be30686eeea4a4155, original package, original authored registers48 sources, SM89, default math, CUDA13.0.48. No tracked production source changes or suite changes. See parent README and attribution/README for dependency/build provenance.

## Findings
The earlier6.6x number compares default NVRTC backend-cache behavior against direct libNVVM compilation. Disabling the vendor cache gives warm API239.051ms NVVM,96.830ms SlangNVRTC,109.032ms CUDA reference. The cache-enabled values are240.976,36.706,8.163ms. Those are different work contracts, despite matching process/API boundaries. Cold process does not imply an empty persistent backend cache.

The reduced IR experiment adds explicit zero-extension to i64 before only two local-array GEPs, whose indices are modulo48 and therefore0–47. Vendor compile drops226.871 to99.016ms, with byte-identical79,537-byte PTX in every measured replay. Explicit sign-extension remains228.567ms. Changing only one GEP gives128.760/124.329ms. The original Slang provider passes LLVM i32 indices directly to CreateGEP; LLVM implicitly sign-extends narrow pointer offsets. The exact two-index patch is narrow/update-gep-zext.patch.

This is evidence for an avoidable optimizer path caused by noncanonical bounded indices. It is not proof of the particular proprietary pass or of NVRTC's exact hidden input. The public LTO export is opaque, and LLVM14 llvm-dis rejects it. No fabricated CUDA LLVM listing is used. GPU runtime checks need not be repeated for the two-index change: all measured replay PTX bytes equal the already validated original artifact; no new runtime claim is made.

## Reproduction
From slang-nvvm-comparison root, run these sequentially, with no build/benchmark concurrency:

```powershell
python -X utf8 build/investigation/nvrtc-ir-comparison/cache_compare.py
python -X utf8 build/investigation/nvrtc-ir-comparison/nvrtc_capture.py
python -X utf8 build/investigation/nvrtc-ir-comparison/canonicalize.py
python -X utf8 build/investigation/nvrtc-ir-comparison/narrow_ir.py
python -X utf8 build/investigation/nvrtc-ir-comparison/path_checks.py
python -X utf8 build/investigation/nvrtc-ir-comparison/report.py
```

cache_compare.py uses the original lean comparison driver and original package. Nine process-cold and15warm API samples per implementation/cache combination; three rounds with rotating configuration order and two warmups per resident service. Every output must match the earlier same-path PTX. CUDA_CACHE_DISABLE=1 is child-process-only, default mode removes that override. No user cache is cleared.144total measured lean compilations. Smoke observations were excluded from the final table.

path_checks.py independently checks --no-cache, LTO frontend export, and LTO preoptimization with seven rotated samples and discarded warmups. These are nvrtcCompileProgram call times, not complete API times. LTO is a different pipeline and the times must not be subtracted as if they were normal PTX phase slices. It also creates a private empty CUDA_CACHE_PATH, makes four requests in one fresh process and four in another, preserving the resulting files. First request152ms versus subsequent~8ms and next-process first43ms demonstrates persistent reuse plus process initialization.

## IR preparation and controls
Built llvm-dis and opt with native CMake from the same existing LLVM14.0.6 checkout (f28c006a5895fc0e329fe15fead81e37457cb1d1). Commands: cmake.exe --build build/nvvm-provider/llvm-build --config Release --target llvm-dis --parallel8, then opt. Build logs are retained. The utility builds did not modify the packaged provider/compiler binaries.

canonicalize.py saves exact opt outputs, options and vendor replay samples. mem2reg and simplifycfg do not help; instcombine reduces vendor compilation to~99ms. O1/O2 were additional diagnostic controls; newer LLVM attributes nofree/nosync/mustprogress/willreturn were stripped from their text before passing to the LLVM7 compatibility reader. The unstripped/stripped files and initial rejection log are retained. Reported speedups are vendor compilation times only, not opt.exe process time. O2 was not runtime-qualified.

narrow_ir.py isolates the useful transformation and includes explicit sign-extension, scalar descriptor loads, and single-GEP controls. Seven rotated samples after warmups. Original, both GEP-extension controls, and both one-GEP controls must match original PTX on every sample. Shader sources are never generated or edited; these are private diagnostic IR transforms.

metadata-controls.json retains seven-sample controls for removing invariant.load, adding only provably bounded nuw/nsw arithmetic flags, kernel nounwind, and local alignment16. Exact inputs and final PTX are at this directory root. Reproduce by importing attribution/replay.py compile_ir and rotating those input files seven times after discarded warmups. None reproduced the zero-extension benefit. Earlier local-inbounds experiment is retained in attribution/replay/inbounds-results.json.

## Code location and next step
source/slang/slang-emit-nvvm.cpp, kIROp_GetElementPtr handling around12766, lowers address->index to a value and passes it unchanged through emitSequentialElementPointer. source/slang-llvm-nvvm/slang-llvm-nvvm.cpp:2518–2556 creates GEP using that LLVM integer directly. A future fix should preserve source signedness or prove nonnegative bounds and normalize to the target pointer-index width. The provider API handle does not itself encode signedness. Do not blanket-zext arbitrary signed offsets or add inbounds without proof.

Measure uncached compiler throughput and persistent-cache-hit latency separately in future suite work. This investigation changes neither the suite nor its stored release results. Previous investigation report pages now link to the cache correction, while raw historical samples remain untouched.
