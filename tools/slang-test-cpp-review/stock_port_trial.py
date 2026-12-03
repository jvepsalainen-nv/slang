"""Run native stock port ablations with fresh fixtures, authoritative stock and exclusive CPU affinity."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from archive_evidence import digest
from blocking_matrix import capture_programs
from ci_config_trial import ci_args
from ledger import ledger
from replay_trial_review import inspect_native, read, save
from source_read_review import normalize_sdk_path
from stock_port_build import PROJECT
from trial_sampler import measure
from verify_schedule import ScheduleAudit


def run_arm(
    root,
    corrected,
    source,
    cfg,
    suite,
    mode,
    rep,
    stage,
    performance_cores,
    *,
    matched_count=None,
    builds=None,
):
    if builds is None:
        builds = root
    cores = matched_count if matched_count is not None else (4 if suite == "cpu" else 8)
    slots = cores
    name = (
        f"{cfg.lower()}-{suite}-{cores}c-{slots}s-{mode}"
        if matched_count is not None
        else f"{cfg.lower()}-{suite}-{mode}-r{rep}"
    )
    arm = root / "arms" / name
    arm.mkdir(exist_ok=True, parents=True)
    if (arm / "summary.json").exists():
        return
    if (arm / "protocol.json").exists():
        raise ValueError(f"Existing incomplete arm needs inspection: {arm}")
    official = corrected / (
        "Debug/stock/Debug/bin" if cfg == "Debug" else "fixed/stock/Release/bin"
    )
    candidate = corrected / (
        "Debug/build/Debug/bin" if cfg == "Debug" else "fixed/build/Release/bin"
    )
    product_paths = subprocess.check_output(
        [
            "git",
            "-C",
            str(source),
            "grep",
            "-l",
            "-z",
            "-E",
            "^[[:space:]]*//[[:space:]]*TEST([^:]*)?:EXECUTABLE:",
            "HEAD",
            "--",
            "tests",
            "docs/generated/tests",
        ]
    )
    products = {
        Path(p.decode().split(":", 1)[1]).stem + ".exe" for p in product_paths.split(b"\0") if p
    }
    sdk = root / "sdks" / name / cfg / "bin"
    shutil.copytree(official.parent, sdk.parent, ignore=shutil.ignore_patterns(*products))
    exe_name = "slang-test-cpp.exe" if mode == "prototype" else "slang-test.exe"
    identities = read(corrected / cfg / "binaries.json")
    worker_side = "stock" if mode == "stock" else "build"
    if mode == "prototype":
        shutil.copyfile(candidate / exe_name, sdk / exe_name)
        expected_runner = identities["build"][exe_name]
    elif mode == "stock":
        expected_runner = identities["stock"][exe_name]
    else:
        variant = "matched-control" if mode == "control" else "ported"
        shutil.copyfile(builds / cfg / variant / exe_name, sdk / exe_name)
        expected_runner = read(builds / cfg / "binaries.json")[variant]
    if mode != "stock":
        shutil.copyfile(candidate / "test-server.exe", sdk / "test-server.exe")
    if (
        digest(sdk / exe_name) != expected_runner
        or digest(sdk / "test-server.exe") != identities[worker_side]["test-server.exe"]
    ):
        raise ValueError(f"Different {cfg} {mode} runner or worker")
    fixture = Path(tempfile.mkdtemp(prefix="slang-stock-port-")) / "suite"
    stage(source, fixture)
    topology, logical = performance_cores(cores)
    mask = sum(1 << cpu for cpu in logical)
    flags = (
        ci_args("nogpu", cfg.lower(), slots, False)
        if suite == "cpu"
        else ["-use-test-server", "-server-count", str(slots)]
    )
    if suite == "generated":
        flags += [
            "-test-dir",
            "docs/generated/tests",
            "-expected-failure-list",
            "docs/generated/tests/_meta/expected-failures.txt",
        ]
    env = {}
    if suite == "cpu":
        env.update(
            SLANG_RUN_SPIRV_VALIDATION="1",
            SLANG_USE_SPV_SOURCE_LANGUAGE_UNKNOWN="1",
            SLANG_DISABLE_AVX512="1",
        )
        if cfg == "Release":
            env["VK_INSTANCE_LAYERS"] = "VK_LAYER_KHRONOS_validation"
    if mode == "blocking":
        flags.append("-blocking-test-server-input")
    scheduled = mode in ("scheduled", "compatible", "prototype")
    if scheduled:
        env["SLANG_CPP_EVENTS"] = str(arm / "events.jsonl")
        if mode in ("scheduled", "prototype"):
            history = (
                corrected.parent
                / "production-trial/v3"
                / ("resources-generated-8" if suite == "generated" else "resources-default-8")
                / "history.json"
            )
            expected = read(corrected / "fixed/matrix.json")["history"][
                "generated" if suite == "generated" else "default"
            ]
            if digest(history) != expected:
                raise ValueError(f"Unmatched history at {history}")
            flags += (
                ["--cpp-schedule", "history", "--cpp-history", str(history)]
                if mode == "prototype"
                else ["-test-schedule-history", str(history)]
            )
        else:
            flags += ["-dependency-safe-schedule"]
    command = [str(sdk / exe_name), *flags]
    protocol = dict(
        command=command,
        env=env,
        fixture=str(fixture),
        config=cfg.lower(),
        suite=suite,
        mode=mode,
        physical_cores=cores,
        server_limit=slots,
        logical=logical,
        mask=hex(mask),
        revision=subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
        ).strip(),
        topology=topology,
        runtime_binaries={
            n: digest(sdk / n)
            for n in (
                exe_name,
                "test-server.exe",
                "slang-compiler.dll",
                "slang-unit-test-tool.dll",
                "slang-glslang.dll",
            )
        },
    )
    save(arm / "protocol.json", protocol)
    # Build a child-only environment. Clearing and rebuilding os.environ on Windows
    # can discard inherited empty-value entries used by Git on the next fixture.
    child_env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("SLANG_CPP_", "SLANG_FAULT_"))
        and key
        not in (
            "SLANG_RUN_SPIRV_VALIDATION",
            "SLANG_USE_SPV_SOURCE_LANGUAGE_UNKNOWN",
            "SLANG_DISABLE_AVX512",
            "VK_INSTANCE_LAYERS",
        )
    }
    child_env.update(env)
    child_env["PATH"] = str(sdk) + os.pathsep + os.environ["PATH"]
    print("Starting", name, flush=True)
    measure(
        fixture,
        arm / "run",
        command,
        affinity=mask,
        deadline_s=21600 if matched_count is not None else 5400,
        env=child_env,
    )
    r = read(arm / "run.json")
    if (
        r["remaining_after_cleanup"]
        or r.get("supervisor_intervention")
        or r["job_affinity_mask"] != hex(mask)
        or r["coordinator_affinity_mask"] != hex(mask)
    ):
        raise ValueError(f"Invalid process-tree measurement at {name}")
    signals = ledger(arm)
    capture_programs(arm, products)
    audit = None
    faults = []
    if scheduled:
        a = ScheduleAudit(slots, slots)
        with (arm / "events.jsonl").open(encoding="utf-8") as events:
            for e in map(json.loads, events):
                a.observe(e)
                if e["event"] in ("worker_fault", "shutdown_fault", "output_error", "unresolved"):
                    faults.append(
                        {k: e.get(k) for k in ("event", "case", "fault", "replay", "stage")}
                    )
        audit = a.finish(set(signals))
    roots = [
        n
        for n in (".slang-replays", ".slang-replays-test", ".slang-replays-fs-test")
        if (fixture / n).is_dir()
    ]
    sessions = inspect_native(fixture, {}, {}, roots)
    normalize_sdk_path(protocol, fixture, sessions)
    save(arm / "recordings.json", sessions)
    cpu = r["tree_user_cpu_s"] + r["tree_kernel_cpu_s"]
    summary = dict(
        arm=name,
        mode=mode,
        config=cfg,
        suite=suite,
        cores=cores,
        servers=slots,
        rep=rep,
        wall_s=r["parent_wall_s"],
        cpu_s=cpu,
        mean_cores=cpu / r["parent_wall_s"],
        peak_gib=r["peak_job_commit_bytes"] / 2**30,
        exit=r["exit_code"],
        after_cleanup=r["remaining_after_cleanup"],
        at_grace=r["survivors"]["processes"],
        cases=read(arm / "cases-summary.json"),
        schedule=audit,
        faults=faults,
        replay_count=len(sessions),
        replay_issues=[s["directory"] for s in sessions if s["issue"]],
    )
    save(arm / "summary.json", summary)
    print("Finished", name, round(summary["wall_s"], 2), summary["cases"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("out", "corrected", "harness"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--cfg", choices=("Release", "Debug"), required=True)
    p.add_argument("--suite", choices=("generated", "default", "cpu"), required=True)
    p.add_argument(
        "--modes",
        nargs="+",
        choices=("stock", "control", "buffer", "blocking", "compatible", "scheduled"),
        required=True,
    )
    p.add_argument("--rep", type=int, default=1)
    args = p.parse_args()
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from stage import stage

    source = (
        PROJECT.parent / "slang"
        if args.cfg == "Release"
        else args.corrected.parent / "ci-configurations/debug-fixture"
    )
    while not (args.out / args.cfg / "binaries.json").is_file():
        time.sleep(5)
    for mode in args.modes:
        with local_experiment():
            run_arm(
                args.out,
                args.corrected,
                source,
                args.cfg,
                args.suite,
                mode,
                args.rep,
                stage,
                performance_cores,
            )
