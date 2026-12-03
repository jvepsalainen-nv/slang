# Full-suite device-key ordering on upstream Slang

Windows x64 Release at `f09b2bbfeff510b91e174abf012431b7acc32970` on eight physical performance cores with eight servers. The pristine control reported 21,887 cases in 452.30 s. Calibration took 454.59 s and identified 1,033 eligible files among 6,924 discovered, with 39 distinct graphics-key sequences. Every scored arm ran the full default selection.

| Runner | Repeat | Normal → ordered seconds | Time reduction | Graphics creations | Peak cached graphics devices | Peak adapter VRAM GiB | Moved files | Different case histories / final verdicts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Upstream | 1 | 453.02 → 454.93 | -0.42% | 333 → 354 | 68 → 69 | 16.27 → 20.35 | 1033 | 0 / 0 |
| Upstream | 2 | 457.80 → 453.24 | +1.00% | 343 → 346 | 70 → 68 | 19.39 → 16.12 | 1033 | 0 / 0 |
| Upstream + four patches | 1 | 372.03 → 373.01 | -0.26% | 347 → 339 | 70 → 69 | 19.57 → 16.21 | 1033 | 0 / 0 |
| Upstream + four patches | 2 | 369.09 → 372.04 | -0.80% | 341 → 332 | 69 → 68 | 18.69 → 15.87 | 1033 | 0 / 0 |

| Runner | Normal mean s | Ordered mean s | Ordered minus normal s | Time reduction |
|---|---:|---:|---:|---:|
| Upstream | 455.41 | 454.08 | -1.33 | +0.29% |
| Upstream + four patches | 370.56 | 372.52 | +1.96 | -0.53% |

## Worker execution and retained outputs

| Runner | Repeat | Consecutive eligible starts sharing a sequence, normal → ordered | Eligible shader outputs checked | Changed shader outputs | Matching / normal / ordered replay sessions | Changed non-equivalent executables |
|---|---:|---|---:|---:|---|---:|
| Upstream | 1 | 331/455 → 392/440 | 7409 → 7409 | 0 | 99 / 117 / 118 | 0 |
| Upstream | 2 | 336/460 → 401/451 | 7409 → 7409 | 0 | 88 / 119 / 118 | 0 |
| Upstream + four patches | 1 | 370/545 → 544/572 | 7409 → 7409 | 0 | 142 / 142 / 142 | 0 |
| Upstream + four patches | 2 | 368/539 → 531/558 | 7409 → 7409 | 0 | 142 / 142 / 142 | 0 |

Consecutive starts are counted per coordinator thread. A whole file can dispatch several device keys. Each worker caches up to ten entries. The counts measure cache objects across direct workers. Peak adapter VRAM covers all processes on the GPU.

[Per-run results and parity checks](results.json) · [Calibration, source, SDK and history identities](inputs.zip)
