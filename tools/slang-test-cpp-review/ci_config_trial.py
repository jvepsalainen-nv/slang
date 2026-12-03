"""Time Windows CI selections with matched stock and prototype Debug or Release SDKs."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from archive_evidence import digest
from blocking_matrix import capture_programs
from ledger import ledger
from replay_trial_review import read, save
from trial_sampler import measure


def ci_args(tier, config, slots, followup):
    flags = ["-expected-failure-list", "tests/expected-failure-github.txt",
             "-skip-reference-image-generation", "-show-adapter-info",
             "-enable-debug-layers", "true" if config == "release" else "false"]
    if not followup:
        if tier == "nogpu":
            flags += ["-compile-test", "true", "-exclude-list", "tests/tests-require-t4.txt", "-api", "cpu+llvm"]
        else:
            flags += ["-compile-test", "false", "-exclude-list", "tests/tests-require-sm80.txt", "-api", "all-cpu-llvm"]
    flags += ["-use-test-server", "-server-count", str(slots)]
    if tier == "nogpu":
        flags += ["-expected-failure-list", "tests/expected-failure-nogpu.txt"]
    if config == "debug":
        flags += ["-skip-list", "tests/skip-list-debug.txt"]
    if followup:
        flags += ["-include-list", "tests/tests-require-t4.txt"]
    return flags


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("fixed", "source", "harness", "history", "out", "debug-inputs"):
        parser.add_argument("--"+arg, required=True, type=lambda s: Path(s).resolve())
    parser.add_argument("--config", choices=("debug", "release", "debug-prototype"), required=True)
    parser.add_argument("--debug-prototype", type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    sys.path.insert(0,str(args.harness))
    from four_core_trial import performance_cores
    from host_lock import local_experiment
    from stage import stage

    frozen = read(args.fixed/"matrix.json")
    config = "debug" if args.config == "debug-prototype" else args.config
    source = args.source
    sdks = {}
    if config == "debug":
        while not args.debug_inputs.is_file():
            time.sleep(10)
        provenance = read(args.debug_inputs)
        source = Path(provenance["source"])
        sdks["stock"] = Path(provenance["sdk"])
        if args.config == "debug-prototype":
            if not args.debug_prototype:
                parser.error("--debug-prototype is required for the native Debug prototype")
            while not args.debug_prototype.is_file():
                time.sleep(10)
            candidate=read(args.debug_prototype)
            sdks={"prototype":Path(candidate["sdk"])}
            if (digest(sdks["prototype"]/"slang-compiler.dll") != digest(Path(provenance["sdk"])/"slang-compiler.dll")
                    or digest(sdks["prototype"]/"slang-test-cpp.exe") != candidate["coordinator_sha256"]
                    or digest(sdks["prototype"]/"test-server.exe") != candidate["worker_sha256"]):
                raise ValueError("Debug prototype identity or shared compiler changed")
            plan = [("nogpu",4,4,"prototype"), ("nogpu",4,8,"prototype")]
        else:
            # The official Debug build isolates the effect of worker count on stock.
            plan = [("nogpu",4,8,"stock"), ("nogpu",4,4,"stock")]
    else:
        sdks = {"stock":args.fixed/"stock/Release/bin","prototype":args.fixed/"build/Release/bin"}
        plan = [("nogpu",4,8,"stock"), ("nogpu",4,8,"prototype"),
                ("nogpu",4,4,"prototype"), ("nogpu",4,4,"stock"),
                ("t4",8,8,"prototype"), ("t4",8,8,"stock")]
    with local_experiment():
        revision = subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip()
        if config=="debug" and revision!=provenance["commit"]:
            raise ValueError("Debug fixture revision changed")
        if config=="release" and (revision!="783706505ad5635cde24d2f59e6f393bc52d4e95"
                                  or digest(args.history)!=frozen["history"]["default"]):
            raise ValueError("Release controls differ from the frozen trial")
        products = subprocess.check_output(["git","-C",str(source),"grep","-l","-z","-E",
            "^[[:space:]]*//[[:space:]]*TEST([^:]*)?:EXECUTABLE:",revision,"--","tests","docs/generated/tests"])
        product_names = {Path(p.decode().split(":",1)[1]).stem+".exe" for p in products.split(b"\0") if p}
        for side, original in sdks.copy().items():
            # Keep CI fixture writes private, including EXECUTABLE outputs next to the runner.
            dest = args.out/"sdks"/config/side/original.parent.name
            shutil.copytree(original.parent, dest, dirs_exist_ok=True, copy_function=shutil.copy2,
                            ignore=shutil.ignore_patterns(*product_names))
            sdks[side] = dest/original.name
            shared = provenance if config == "debug" else frozen
            for name, expected in shared.get("shared_products", {}).items():
                if digest(sdks[side] / name) != expected:
                    raise ValueError(f"{config} {side} uses a different shared {name}")
            if config == "release":
                runner, worker = ("stock","stock_worker") if side=="stock" else ("candidate","worker")
                exe = "slang-test.exe" if side=="stock" else "slang-test-cpp.exe"
                if (digest(sdks[side]/exe)!=frozen[runner] or digest(sdks[side]/"test-server.exe")!=frozen[worker]
                        or digest(sdks[side]/"slang-compiler.dll")!=frozen["compiler"]):
                    raise ValueError("Release SDK binaries differ from the fixed trial")
    for tier,cores,slots,side in plan:
        key = f"{config}-{tier}-{cores}c-{slots}s-{side}"
        with local_experiment():
            root = args.out/"arms"/key
            root.mkdir(parents=True,exist_ok=True)
            if (root/"summary.json").is_file():
                continue
            sdk = sdks[side]
            topo,cpus = performance_cores(cores)
            mask = sum(1 << cpu for cpu in cpus)
            fixture = Path(tempfile.mkdtemp(prefix="slang-ci-profile-")).resolve()/"suite"
            stage(source,fixture)
            env = dict(SLANG_RUN_SPIRV_VALIDATION="1",SLANG_USE_SPV_SOURCE_LANGUAGE_UNKNOWN="1",SLANG_DISABLE_AVX512="1")
            for name in list(os.environ):
                if name.startswith(("SLANG_CPP_","SLANG_FAULT_")):
                    del os.environ[name]
            os.environ.update(env)
            if config=="release":
                os.environ["VK_INSTANCE_LAYERS"]="VK_LAYER_KHRONOS_validation"
                env["VK_INSTANCE_LAYERS"]=os.environ["VK_INSTANCE_LAYERS"]
            else:
                os.environ.pop("VK_INSTANCE_LAYERS",None)
            saved_path=os.environ["PATH"]
            os.environ["PATH"]=str(sdk)+os.pathsep+saved_path
            print("Starting",key,flush=True)
            passes=[]
            try:
                for part in (("primary","t4-only") if tier=="t4" else ("primary",)):
                    arm=root/part
                    arm.mkdir(exist_ok=True)
                    exe=sdk/("slang-test.exe" if side=="stock" else "slang-test-cpp.exe")
                    command=[str(exe),*ci_args(tier,config,slots,part=="t4-only")]
                    if side=="prototype":
                        command += ["--cpp-schedule","history","--cpp-history",str(args.history),"--cpp-events",str(arm/"events.jsonl")]
                    save(arm/"protocol.json",dict(command=command,fixture=str(fixture),env=env,revision=revision,
                        runner=digest(exe),worker=digest(sdk/"test-server.exe"),physical_cores=cores,logical=cpus,mask=hex(mask),
                        topology=topo,server_limit=slots,config=config,tier=tier,side=side))
                    measure(fixture,arm/"run",command,affinity=mask,deadline_s=5400)
                    r=read(arm/"run.json")
                    if (r["remaining_after_cleanup"] or r.get("supervisor_intervention") or
                            r["job_affinity_mask"]!=hex(mask) or r["coordinator_affinity_mask"]!=hex(mask)):
                        raise RuntimeError(f"Unverified CI-profile arm {key}/{part}")
                    ledger(arm)
                    capture_programs(arm,product_names)
                    passes.append(dict(part=part,wall_s=r["parent_wall_s"],peak_gib=r["peak_job_commit_bytes"]/2**30,
                        cpu_s=r["tree_user_cpu_s"]+r["tree_kernel_cpu_s"],exit=r["exit_code"],empty=r["remaining_after_cleanup"],
                        cases=read(arm/"cases-summary.json")))
            finally:
                os.environ["PATH"]=saved_path
            save(root/"summary.json",dict(key=key,passes=passes,wall_s=sum(p["wall_s"] for p in passes)))
            print("Finished",key,read(root/"summary.json")["wall_s"],flush=True)

if __name__=="__main__":
    main()
