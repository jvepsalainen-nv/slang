"""Replay the lone Release 16/16 LLVM verdict difference with its original runner binaries."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from archive_evidence import bundle, digest
from ledger import ledger
from replay_trial_review import read, save
from stock_port_build import PROJECT
from trial_sampler import measure

SOURCE = "tests/cpu-program/odd-sized-buffer-init.slang"
CASE = SOURCE + " (llvm)"
PRODUCT = SOURCE + ".llvm.actual.txt"


def run(root, harness):
    import subprocess
    sys.path.insert(0, str(harness))
    from host_lock import local_experiment
    from stage import stage

    dest = root / "odd-sized-buffer-control"
    with local_experiment():
        dest.mkdir(exist_ok=True, parents=True)
        results = []
        for ordinal, side in enumerate(("stock", "prototype", "scheduled", "stock"), 1):
            original = root / "arms" / ("release-default-16c-16s-" + side)
            protocol = read(original / "protocol.json")
            repo = PROJECT.parent / "slang"
            revision = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
            if revision != protocol["revision"]:
                raise ValueError(f"Different source revision at {repo}")
            arm = dest / f"{ordinal}-{side}"
            if not (arm / "result.json").exists():
                arm.mkdir(exist_ok=True)
                if (arm / "run.json").exists() or (arm / "protocol.json").exists():
                    raise RuntimeError(f"Inspect interrupted reproduction at {arm}")
                scratch = Path(tempfile.mkdtemp(prefix="slang-odd-buffer-"))
                fixture = scratch / "suite"
                stage(repo, fixture)
                src_bin = Path(protocol["command"][0]).parent
                sdk = scratch / "Release/bin"
                shutil.copytree(src_bin.parent, sdk.parent)
                for name, value in protocol["runtime_binaries"].items():
                    if digest(sdk / name) != value:
                        raise ValueError(f"Changed runtime input {name}")
                command = [str(sdk / Path(protocol["command"][0]).name), *protocol["command"][1:], SOURCE]
                env = {k:v for k,v in os.environ.items() if not k.startswith(("SLANG_CPP_", "SLANG_GPU_", "SLANG_FAULT_", "SLANG_TOT_"))
                       and k not in ("SLANG_RUN_SPIRV_VALIDATION","SLANG_USE_SPV_SOURCE_LANGUAGE_UNKNOWN",
                                     "SLANG_DISABLE_AVX512","VK_INSTANCE_LAYERS")}
                overrides = dict(protocol["env"])
                if "SLANG_CPP_EVENTS" in overrides:
                    overrides["SLANG_CPP_EVENTS"] = str(arm / "events.jsonl")
                env.update(overrides)
                env["PATH"] = str(sdk) + os.pathsep + env["PATH"]
                save(arm / "protocol.json", dict(command=command, env=overrides, mask=protocol["mask"],
                     revision=revision, runtime_binaries=protocol["runtime_binaries"], fixture=str(fixture)))
                measure(fixture, arm / "run", command, affinity=int(protocol["mask"],16), deadline_s=300, env=env)
                outcome = read(arm / "run.json")
                if outcome["remaining_after_cleanup"] or outcome.get("supervisor_intervention") or outcome["job_affinity_mask"] != protocol["mask"]:
                    raise ValueError(f"Invalid reproduction at {arm}")
                cases = ledger(arm)
                artifact = fixture / PRODUCT
                if artifact.is_file():
                    shutil.copyfile(artifact, arm / "llvm.actual.txt")
                prior = Path(protocol["fixture"]) / PRODUCT
                save(arm / "result.json", dict(side=side, target=cases.get(CASE), selection=sorted(cases),
                     case_summary=read(arm / "cases-summary.json"), exit=outcome["exit_code"],
                     output_bytes=artifact.stat().st_size if artifact.is_file() else None,
                     output_sha256=digest(artifact) if artifact.is_file() else None,
                     original_bytes=prior.stat().st_size if prior.is_file() else None,
                     original_sha256=digest(prior) if prior.is_file() else None))
            results.append(read(arm / "result.json"))
        save(dest / "control.json", results)
        review = PROJECT / "tools/slang-test-cpp/review/stock-ports-default-core-sweep"
        files = [p for p in dest.rglob("*") if p.is_file() and p.name != "run.activity-live.jsonl"]
        record = bundle(review / "odd-sized-buffer-control.zip", files, dest)
        save(review / "odd-sized-buffer-control.json", dict(runs=results, archive=record))
        print(json.dumps([(r["side"], r["target"], r["output_bytes"]) for r in results]), flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
