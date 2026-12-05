# Registers-48 vendor compilation attribution

Separate investigation; original suite and original six-workload data are unchanged. Prototype e627c299d391ec4d7e765b6be30686eeea4a4155, CUDA13.0.48, SM89, O3, RTX4090. See parent README for full dependency provenance.

## Reproduction
From the investigation worktree root:

```powershell
python -X utf8 build/investigation/attribution/collect.py
python -X utf8 build/investigation/attribution/replay.py
python -X utf8 build/investigation/attribution/report.py
```

collect.py uses the preserved original package and the separately staged diagnostic package. It collects three process-cold and ten warm profiles after two warmups for registers48/registers16/loops8; every PTX hash must equal the original benchmark. Diagnostic checkpoint logs and original lifecycle samples remain next to each case. The first diagnostic DLL contains timing only; capture-package is a subsequent build adding an opt-in input dump. The latter is not used for timing results. provenance.json pins their hashes.

To rebuild probes, apply instrumentation.patch at the pinned checkout and use the existing native Release build (`cmake.exe --build --preset release --target slangc --parallel 4`). Copy the compiler DLL to a separate diagnostic package. Set SLANG_INVESTIGATION_TIMING=1 to print checkpoint intervals. Set SLANG_INVESTIGATION_CAPTURE to an absolute file path for a separate, untimed compile to capture the exact NVVM IR; capture.log records downstream options. Original source was restored after preserving the patch and diagnostic packages.

Direct replay loads the same private libNVVM DLL, creates fresh vendor programs, adds captured IR, optionally verifies, compiles, copies PTX and destroys programs. No Slang or LLVM-provider work is inside these times. Seven rotated warm samples per control after one discarded warmup. Same exact options -arch=compute_89 -opt=3 except the labelled O0 control. Original and skip-verify output must match original benchmark PTX byte-for-byte. The no-unroll controls add supported self-referential llvm.loop metadata to only the selected backedges.

## Additional controls
shape-results.json has seven rotated samples per shape. Each exact input is in replay/48_slots_96_updates.ll, replay/48_slots_32_updates.ll, replay/16_slots_96_updates.ll, and replay/16_slots_32_updates.ll. Reproduce with replay.compile_ir(input.read_bytes()); discard a warmup, rotate the four inputs seven times, retain the nvvmCompileProgram interval. Only the update compare changes96 to32 for the iteration control. The16-slot control changes allocation/GEP array type, initialization bound, and both modulo divisors from48 to16. These deliberately alter semantics and are not runtime comparisons. The final division is unchanged.

inbounds-results.json alternates original and inbounds_local_gep.ll seven times after discarded warmups. Only the three bounded local-array GEPs gain inbounds. No meaningful compilation benefit appeared. This does not justify general inbounds assumptions elsewhere.

Runtime controls use the existing unchanged compare-runtime.exe and original package. Exact replay PTX is loaded for original/no_unroll_init/no_unroll_update/no_unroll_both. Command arguments: cuda registers_48 <runtime-controls directory> <variant.bin> 2097152 8 10. Run two rounds, rotating variant order by one. Parent run.py runtime() supplies the same environment and records independent CPU checks before/after. All eight invocations passed; raw GPU samples are in runtime-controls/results.json. The two rounds are exploratory, not a long-term runtime qualification.

## Interpretation and limits
Warm registers48 code generation is dominated by nvvmCompileProgram. Verification costs under1ms; provider emission is around0.5ms; shared Slang IR work around1ms. Direct replay reproduces about232ms; disabling update-loop unrolling reduces it to28ms and both loops to6.7ms. No production policy change is proposed. Runtime controls do not establish an improvement.

The probes identify API boundaries, not NVIDIA internal optimizer passes. Unrolling and subsequent optimization of expanded IR are not separated. CUDA/NVRTC also produces heavily unrolled PTX, so final code size alone does not explain the gap. Original versus diagnostic sequential runs have some timing variation (about251 versus240ms warm code generation on registers48); output equality and direct replay independently confirm the dominant cost. Probe logging is accounted for in the residual, and capture I/O is outside measured runs.

The next narrow investigation would be vendor pass profiling on the captured minimal IR, or an IR-preparation/unroll-policy experiment with numerical and runtime checks. No generic NVVM fixes, suite edits, releases, or commits were made here.
