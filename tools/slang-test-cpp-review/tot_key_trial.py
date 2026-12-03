"""Time a counterbalanced full-suite device-key ordering comparison at pinned upstream ToT."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from archive_evidence import digest
from blocking_matrix import capture_programs
from ci_config_review import device_memory
from gpu_worker_placement import cache_metrics
from ledger import ledger
from replay_trial_review import inspect_native, read, save
from source_read_review import normalize_sdk_path
from stock_port_core_review import stock_rpc_diagnostics
from tot_key_build import PIN, build, source
from trial_sampler import measure
from verify_schedule import ScheduleAudit

ORDER = ("r1-stock-off", "r1-stock-on", "r1-port-on", "r1-port-off",
         "r2-port-off", "r2-port-on", "r2-stock-on", "r2-stock-off")


def invocation(root, name, history, logical, products, stage):
    variant = "pristine" if name == "pristine" else ("port" if "-port-" in name else "stock")
    mode = "training" if name == "calibration" else ("file" if name.endswith("-on") else "normal")
    index = ("pristine", "calibration", *ORDER).index(name)
    native_invocation(root, name, history, logical, products, stage, variant=variant, mode=mode,
                      index=index, source_repo=root/"upstream")


def native_invocation(root, name, history, logical, products, stage, *, variant, mode, index,
                      source_repo, extra_env=None, selection=(), sdk_source=None):
    arm = root / "arms" / name
    result = arm / "result.json"
    if result.exists():
        return
    ordered = mode == "file"
    scheduled = variant in ("port", "prototype")
    sdk_source = sdk_source or variant
    arm.mkdir(exist_ok=True, parents=True)
    if not (arm / "run.json").is_file():
        if (arm / "protocol.json").exists():
            raise RuntimeError(f"Inspect interrupted native invocation at {arm}")
        # Equal-length roots prevent SDK path-length differences from affecting encoded artifacts.
        sdk = root / "sdks" / f"arm{index:02}" / "Release/bin"
        shutil.copytree(root / sdk_source / "Release/bin", sdk, ignore=shutil.ignore_patterns(*products))
        support = read(root / sdk_source / "sdk-support.json")
        for folder in ("include", "lib"):
            shutil.copytree(root / sdk_source / "Release" / folder, sdk.parent / folder)
        for relative, fingerprint in support.items():
            if digest(sdk.parent / relative) != fingerprint:
                raise ValueError(f"Inconsistent SDK support file {relative}")
        hashes = read(root / sdk_source / "binaries.json")
        runtime = {k:digest(sdk / k) for k in hashes if Path(k).name not in products}
        assert all(hashes[k] == value for k,value in runtime.items())
        fixture = Path(tempfile.mkdtemp(prefix="slang-tot-key-")).resolve() / "suite"
        stage(source_repo, fixture)
        assert len(logical) == 8
        mask = sum(1 << c for c in logical)
        executable = "slang-test-cpp.exe" if variant == "prototype" else "slang-test.exe"
        command = [str(sdk / executable), "-use-test-server", "-server-count", "8"]
        env = {k:v for k,v in os.environ.items()
               if not k.startswith(("SLANG_CPP_", "SLANG_TOT_", "SLANG_GPU_", "SLANG_FAULT_"))
               and k not in ("SLANG_RUN_SPIRV_VALIDATION","SLANG_USE_SPV_SOURCE_LANGUAGE_UNKNOWN",
                             "SLANG_DISABLE_AVX512","VK_INSTANCE_LAYERS","SLANG_RECORD_LAYER","SLANG_RECORD_PATH")}
        env["PATH"] = str(sdk) + os.pathsep + env["PATH"]
        overrides = {}
        if variant != "pristine":
            overrides["SLANG_TOT_DEVICE_RUN_DIR"] = str(arm)
        if mode == "training":
            overrides["SLANG_TOT_DEVICE_TRAIN"] = "1"
        if ordered:
            overrides["SLANG_TOT_DEVICE_MANIFEST"] = str(root / "manifest.tsv")
        if scheduled:
            if variant == "prototype":
                command += ["--cpp-schedule", "history", "--cpp-history", str(history)]
            else:
                command += ["-test-schedule-history", str(history)]
            overrides["SLANG_CPP_EVENTS"] = str(arm / "events.jsonl")
        command.extend(selection)
        overrides.update(extra_env or {})
        env.update(overrides)
        save(arm / "protocol.json", dict(command=command, env=overrides, runtime_binaries=runtime,
             variant=variant, ordered=ordered, order_mode=mode, logical=logical, mask=hex(mask), revision=PIN, sdk_support=support,
             history_sha256=digest(history) if scheduled else None,
             manifest_sha256=digest(root/"manifest.tsv") if ordered else None, fixture=str(fixture)))
        print("Starting",name,flush=True)
        measure(fixture,arm/"run",command,affinity=mask,deadline_s=5400,env=env)
    p,r = read(arm/"protocol.json"),read(arm/"run.json")
    if (r["command"]!=p["command"] or r["job_affinity_mask"]!=p["mask"] or
        r["coordinator_affinity_mask"]!=p["mask"] or r.get("supervisor_intervention") or
        r["remaining_after_cleanup"] or r["verified_tree_empty_s"] is None):
        raise ValueError(f"Invalid allocation or process cleanup at {arm}")
    rows = ledger(arm)
    capture_programs(arm,products)
    fixture = Path(p["fixture"])
    roots = [n for n in (".slang-replays",".slang-replays-test",".slang-replays-fs-test") if (fixture/n).is_dir()]
    sessions = inspect_native(fixture,{},{},roots)
    normalize_sdk_path(p,fixture,sessions)
    save(arm/"recordings.json",sessions)
    schedule,faults = None,[]
    if scheduled:
        audit = ScheduleAudit(8,8)
        with (arm/"events.jsonl").open(encoding="utf-8") as f:
            for e in map(json.loads,f):
                audit.observe(e)
                if e["event"] in ("worker_fault","shutdown_fault","output_error","unresolved"):
                    faults.append(e)
        schedule = audit.finish(set(rows))
    cache = cache_metrics(arm/"cache") if variant!="pristine" else None
    wall = r["parent_wall_s"]
    cpus = (r["tree_user_cpu_s"]+r["tree_kernel_cpu_s"])/wall
    save(result,dict(name=name, variant=variant, ordered=ordered, wall_s=wall, mean_cores=cpus,
        peak_gib=r["peak_job_commit_bytes"]/2**30, vram=device_memory(read(arm/"run.workers.json")),
        cases=read(arm/"cases-summary.json"), cache=cache, schedule=schedule, faults=faults,
        exit=r["exit_code"], grace=r["survivors"], remaining=r["remaining_after_cleanup"],
        stock_rpc=stock_rpc_diagnostics((arm/"run.log").read_text(encoding="utf-8",errors="replace"))))
    print("Finished",name,round(wall,2),len(rows),"cases",flush=True)


def run(root, harness, history, review):
    sys.path.insert(0,str(harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from stage import stage
    with local_experiment():
        root.mkdir(parents=True, exist_ok=True)
        if not (root / "source.json").exists():
            source(root)
        build(root, "pristine", stage)
        _,logical = performance_cores(8)
        files = subprocess.check_output(["git","-C",root/"upstream","grep","-l","-z","-E",
                         "^[[:space:]]*//[[:space:]]*TEST([^:]*)?:EXECUTABLE:",PIN,
                         "--","tests","docs/generated/tests"])
        products = {Path(p.decode().split(":",1)[1]).stem+".exe" for p in files.split(b"\0") if p}
        plan = dict(source=read(root/"source.json"), order=ORDER, logical=logical, history_sha256=digest(history),
                    api="native default selection", suite="full default", build="Windows x64 Release",
                    cache_capacity=10, servers=8, stock_reference="pristine",
                    calibration="separate unscored instrumented stock run")
        if (root/"plan.json").exists() and read(root/"plan.json")!=json.loads(json.dumps(plan)):
            raise ValueError("Pinned matrix inputs changed")
        save(root/"plan.json",plan)
        frozen_history = root / "history.json"
        if not frozen_history.exists():
            shutil.copyfile(history, frozen_history)
        if digest(frozen_history) != plan["history_sha256"]:
            raise ValueError("Frozen scheduler history has changed")
        invocation(root,"pristine",history,logical,products,stage)
        build(root,"stock",stage)
        invocation(root,"calibration",history,logical,products,stage)
        if not (root/"manifest.tsv").exists():
            subprocess.run([sys.executable,"-B",Path(__file__).with_name("tot_device_order.py"),
                            "calibrate",root/"upstream",root/"arms/calibration",root/"manifest.tsv"],check=True)
        build(root,"port",stage)
        for name in ORDER:
            invocation(root,name,history,logical,products,stage)
        if review:
            from tot_key_review import report
            report(root, review)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("root","harness","history"):
        p.add_argument(arg,type=lambda s:Path(s).resolve())
    p.add_argument("--review", type=lambda s:Path(s).resolve(),
                   default=Path(__file__).resolve().parents[1] / "slang-test-cpp/review/tot-device-order")
    a=p.parse_args()
    run(a.root,a.harness,a.history,a.review)
