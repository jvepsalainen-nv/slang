"""Run full-suite device-order treatments on the standalone prototype with frozen SDK and history."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

from archive_evidence import digest
from prototype_key_build import build, prepare
from replay_trial_review import read, save
from tot_key_build import PIN
from tot_key_trial import native_invocation
from tot_request_order import HEADER, audit as request_audit

MODES = ("normal", "file", "fifo", "key")
ORDER = tuple((rep, mode) for rep, modes in ((1, MODES), (2, tuple(reversed(MODES)))) for mode in modes)


def sdk_snapshot(root, prior, variant):
    target = root / variant
    target.mkdir(exist_ok=True)
    sdk = target / "Release/bin"
    original = prior / "port"
    shading_sdk = original / "Release"
    shutil.copytree(shading_sdk, sdk.parent, dirs_exist_ok=True)
    binary = root / "obj/Release/bin/slang-test-cpp.exe"
    shutil.copyfile(binary, sdk / binary.name)
    reference = read(original / "binaries.json")
    actual = {p.relative_to(sdk).as_posix():digest(p) for p in sdk.rglob("*") if p.is_file()}
    if {k:v for k,v in actual.items() if k != binary.name} != reference:
        raise ValueError("The supposedly shared SDK differs from the original full-suite SDK")
    support = read(original / "sdk-support.json")
    if any(digest(sdk.parent / n) != h for n,h in support.items()):
        raise ValueError("The SDK import libraries or headers differ")
    save(target / "binaries.json", actual)
    save(target / "sdk-support.json", support)


def scored_inputs(root, prior, stage):
    prepare(root, prior, stage)
    tool = Path(__file__).with_name("tot_request_order.py")
    applied = root / "request-order-build.json"
    if not (root/"current/binaries.json").exists():
        if applied.exists() or (root/"src/tools/slang-test-cpp/request-order.h").exists():
            raise ValueError("Current standalone reference must precede the experimental overlay")
        build(root, prior, "current", ["slang-test-cpp"])
        sdk_snapshot(root, prior, "current")
    inputs = {p.name:digest(p) for p in (tool, HEADER)}
    files = [root / "src/tools/slang-test-cpp" / n for n in ("coordinator.cpp", "worker.cpp", HEADER.name)]
    if not applied.is_file():
        subprocess.run([sys.executable, "-B", tool, "install", root / "src"],check=True)
        save(applied, dict(inputs=inputs, sources={p.name:digest(p) for p in files}))
    elif read(applied) != dict(inputs=inputs, sources={p.name:digest(p) for p in files}):
        raise ValueError("The installed request-order source differs from the current installer")
    if not (root/"prototype/binaries.json").exists():
        build(root, prior, "request-order", ["slang-test-cpp"])
        sdk_snapshot(root, prior, "prototype")
    for name in ("history.json", "manifest.tsv", "manifest.tsv.json"):
        if (root / name).exists() and digest(root/name) != digest(prior/name):
            raise ValueError(f"Pinned input changed: {name}")
        if not (root/name).exists():
            shutil.copyfile(prior/name,root/name)
    if not (root/"request-manifest.tsv").exists():
        subprocess.run([sys.executable, "-B", tool, "calibrate", prior/"arms/calibration",
                        root/"manifest.tsv", root/"request-manifest.tsv"],check=True)


def exercise(root, prior, stage, products, logical, name, mode, index, owners, selection=()):
    policy = mode if mode in ("fifo", "key") else "home"
    env = {"SLANG_TOT_REQUEST_POLICY":policy, "SLANG_TOT_REQUEST_OWNERS":str(owners),
           "SLANG_TOT_REQUEST_MANIFEST":str(root/"request-manifest.tsv"), "SLANG_TOT_DEVICE_TRAIN":"1"}
    native_invocation(root, name, root/"history.json", logical, products, stage, variant="prototype",
                      mode=mode, index=index, source_repo=prior/"upstream", extra_env=env, selection=selection)
    arm = root / "arms" / name
    result = request_audit(arm, root / "request-manifest.tsv")
    save(arm / "request-audit.json", result)
    if result["errors"] or result["policy"] != policy or result["owners"] != owners:
        raise ValueError(f"Native render-request audit failed in {arm}: {result['errors'][:3]}")


def smoke_selection(root):
    # Interleave measured key sequences to exercise contention while keeping each file intact.
    files = read(root/"manifest.tsv.json")["files"]
    by_rank = {}
    for path, entry in sorted(files.items()):
        by_rank.setdefault(entry["rank"], []).append(path)
    chosen = [names[i] for i in range(3) for names in by_rank.values() if len(names) > i]
    return chosen + ["tests/cpu-program/odd-sized-buffer-init.slang"] if "tests/cpu-program/odd-sized-buffer-init.slang" not in chosen else chosen


def run(root, prior, harness):
    sys.path.insert(0,str(harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from stage import stage
    from tot_request_control import run_locked
    with local_experiment():
        scored_inputs(root, prior, stage)
        _, logical = performance_cores(8)
        prior_plan = read(prior/"plan.json")
        if prior_plan["logical"] != logical:
            raise ValueError("Physical CPU selection differs from the earlier upstream control")
        repo = prior/"upstream"
        files = subprocess.check_output(["git","-C",repo,"grep","-l","-z","-E",
                         "^[[:space:]]*//[[:space:]]*TEST([^:]*)?:EXECUTABLE:",PIN,
                         "--","tests","docs/generated/tests"])
        products = {Path(p.decode().split(":",1)[1]).stem+".exe" for p in files.split(b"\0") if p}
        selected = smoke_selection(root)
        plan = dict(source=read(root/"source.json"), order=[list(row) for row in ORDER], cores=8,
                    logical=logical, servers=8, cache_capacity=10, owners=8,
                    history=digest(root/"history.json"), file_manifest=digest(root/"manifest.tsv"),
                    request_manifest=digest(root/"request-manifest.tsv"), binaries=digest(root/"prototype/binaries.json"),
                    current_binaries=digest(root/"current/binaries.json"), overlay=read(root/"request-order-build.json"),
                    current_reference=["current-before", "current-after"], smoke_files=selected)
        if (root/"plan.json").exists() and read(root/"plan.json") != plan:
            raise ValueError("The benchmark inputs changed")
        save(root/"plan.json", plan)
        run_locked(root, prior)
        for i, mode in enumerate(MODES):
            exercise(root, prior, stage, products, logical, "smoke-"+mode, mode, 20+i, 8, selected)
        smoke = root/"arms/smoke-normal"
        for mode in MODES[1:]:
            alt = root/"arms"/("smoke-"+mode)
            if digest(alt/"cases.jsonl") != digest(smoke/"cases.jsonl"):
                raise ValueError(f"Different case histories in {alt}. Inspect before timing")
            summary = read(alt/"result.json")
            if summary["faults"] or summary["schedule"]["errors"] or summary["remaining"]:
                raise ValueError(f"Unexpected supervisor or scheduler failure in {alt}")
            control = read(smoke/"request-audit.json")
            routed = read(alt/"request-audit.json")
            if control["eligible_payload_multiset_sha256"] != routed["eligible_payload_multiset_sha256"]:
                raise ValueError(f"Different eligible native request arguments in {alt}")
            if mode == "key" and not routed["metrics"].get("actual_write_start_pairs_reversed"):
                raise ValueError(f"No independent files exchanged observable request start order in {alt}")
        for i,(repeat, mode) in enumerate(ORDER):
            if i == 0:
                native_invocation(root, "current-before", root/"history.json", logical, products, stage,
                                  variant="prototype", mode="normal", index=24, source_repo=repo, sdk_source="current")
            exercise(root, prior, stage, products, logical, f"r{repeat}-{mode}", mode, i, 8)
        native_invocation(root, "current-after", root/"history.json", logical, products, stage,
                          variant="prototype", mode="normal", index=25, source_repo=repo, sdk_source="current")
        from prototype_key_review import report
        report(root, prior)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("root","prior","harness"):
        parser.add_argument(name,type=lambda s:Path(s).resolve())
    args=parser.parse_args()
    run(args.root,args.prior,args.harness)
