# Slang CI test-server counts and runner capacity

The primary CI workflow selects a fixed number of native test servers per job. A successful upstream merge run on the trial revision confirms the pool labels and resolved commands. CPU capacity in the table comes from the hosted-runner specification or the project's scaler documentation. The sampled job logs contain commands, results and elapsed times. They do not contain a whole-suite process-tree CPU trace. [Completed workflow](https://github.com/shader-slang/slang/actions/runs/46462871266) · [CI matrix](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/.github/workflows/ci.yml#L551-L820) · [Workflow default](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/.github/workflows/ci-slang-test.yml#L21-L24)

| Main test job | Runner | Documented CPU capacity | Native servers |
|---|---|---:|---:|
| Linux x64 CPU/LLVM | GitHub-hosted Ubuntu 24.04 | 4 vCPUs | 4 |
| Linux ARM64 CPU/LLVM | GitHub-hosted Ubuntu 24.04 ARM | 4 vCPUs | 8 |
| Windows x64 and ARM64 CPU | GitHub-hosted Windows 2022 and Windows 11 ARM | 4 vCPUs | 8 |
| macOS ARM64, including Metal | GitHub-hosted Apple Silicon | 3 CPUs | 3 |
| Linux x64 T4 GPU | GCP scaler, N1 and one NVIDIA T4 | 8 vCPUs in scaler documentation | 8 |
| Linux x64 SM80+ capability | GCP scaler, G2 and one NVIDIA L4 | 8 vCPUs in scaler documentation | 8 |
| Windows x64 T4 GPU | GCP scaler, N1 and one NVIDIA T4 | 8 in scaler documentation, 4 in template-creation script | 8 |

GitHub documents the hosted allocations for public repositories. GCP vCPUs generally represent hardware threads. The local primary experiment pins one logical CPU per physical performance core. The generated-test nightly separately uses four test servers on hosted Ubuntu 22.04. [Hosted runner specifications](https://docs.github.com/en/actions/reference/runners/github-hosted-runners#standard-github-hosted-runners-for-public-repositories) · [GCP CPU topology](https://docs.cloud.google.com/compute/docs/instances/set-threads-per-core) · [Scaler machine sizes](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/extras/scaler/README.md#L294-L305) · [Windows T4 template](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/extras/scaler/packer/windows-gpu-runner.pkr.hcl#L139-L145) · [Generated nightly](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/.github/workflows/nightly-slang-test.yml#L168-L177)

The T4 and L4 lanes restrict APIs and filter most CPU-only cases. More workers can overlap the CPU portions of different GPU tests, but these lanes have fewer independent CPU-only jobs to fill device waits than an unfiltered workstation run. The two hosted ARM64 CPU jobs and the Windows x64 CPU job already exercise two servers per allocated vCPU. Their configuration alone gives no measured utilization or speedup from oversubscription. [GPU-tier selection](https://github.com/shader-slang/slang/blob/783706505ad5635cde24d2f59e6f393bc52d4e95/.github/workflows/ci-slang-test-container.yml#L165-L197)
