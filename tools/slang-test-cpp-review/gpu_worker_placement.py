"""Compare unrestricted, floating two-permit and fixed two-owner GPU scheduling on eight P cores."""

import argparse
from collections import Counter
import csv
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from archive_evidence import digest
from ci_config_review import cases, device_memory
from ledger import ledger
from replay_trial_review import read, save
from stock_port_build import PROJECT
from stock_port_core_review import stock_rpc_diagnostics
from trial_sampler import measure
from verify_schedule import ScheduleAudit

PREFIXES = ("tests/compute/", "tests/diagnostics/")
MODES = ("stock", "unrestricted", "floating", "fixed")


def cache_metrics(folder):
    changes, gfx_pids, counts, failures = [], set(), Counter(), []
    for path in sorted(folder.glob("*.csv")):
        pid = int(path.stem.split("-")[0])
        live = {}
        with path.open(newline="") as stream:
            for timestamp, action, api, index, size, status in csv.reader(stream):
                timestamp, api, index, size, status = map(int, (timestamp, api, index, size, status))
                counts[action] += 1
                # The pinned RHI enum has D3D11, D3D12, Vulkan, Metal and WGPU at these values.
                gfx = api in (1, 2, 3, 4, 7)
                delta = 0
                if action == "create":
                    if index in live:
                        raise ValueError(f"Duplicate cache creation in {path}")
                    live[index] = api
                    if gfx:
                        gfx_pids.add(pid)
                        delta = 1
                        counts["graphics_create"] += 1
                elif action == "evict":
                    assert live.pop(index) == api
                    delta = -int(gfx)
                elif action == "hit":
                    assert live[index] == api
                    counts["graphics_hit"] += int(gfx)
                elif action == "clear":
                    delta = -sum(v in (1, 2, 3, 4, 7) for v in live.values())
                    live.clear()
                elif action == "failed":
                    failures.append(dict(pid=pid, api=api, status=status))
                else:
                    raise ValueError(action)
                if size != len(live):
                    raise ValueError(f"Cache trace count mismatch at {path}, {timestamp}")
                if delta:
                    changes.append((timestamp, delta))
        if live:
            # A crashed worker may have released its devices on process exit without a clear event.
            counts["uncleared_process_logs"] += 1
    active = peak = 0
    for _, delta in sorted(changes):
        active += delta
        peak = max(active, peak)
    if not counts["graphics_create"]:
        raise ValueError("No cached graphics device creation was measured")
    return dict(graphics_pids=sorted(gfx_pids), peak_graphics_entries=peak,
                counts=dict(counts), failures=failures, last_observed_entries=active)


def run_arm(root, corrected, full, n, rep, mode, stage):
    arm = root / "arms" / f"{n}s-r{rep}-{mode}"
    if (arm / "result.json").exists():
        return
    arm.mkdir(parents=True, exist_ok=True)
    scheduled = mode in ("unrestricted", "floating", "fixed")
    sdk = root / "sdks" / arm.name / "Release/bin"
    if not (arm / "run.json").exists():
        if (arm / "protocol.json").exists():
            raise ValueError(f"Inspect interrupted run at {arm}")
        stock = corrected / "fixed/stock/Release/bin"
        build = root / "build/obj/Release/bin"
        binaries = read(root / "build/binaries.json")
        known = read(corrected / "Release/binaries.json")
        shutil.copytree(stock.parent, sdk.parent)
        if mode != "reference":
            shutil.copyfile(build / "render-test-tool.dll", sdk / "render-test-tool.dll")
        if scheduled:
            shutil.copyfile(build / "slang-test.exe", sdk / "slang-test.exe")
            shutil.copyfile(corrected / "fixed/build/Release/bin/test-server.exe", sdk / "test-server.exe")
        identities = {name: digest(sdk / name) for name in (
            "slang-test.exe", "test-server.exe", "render-test-tool.dll", "slang-compiler.dll",
            "slang-unit-test-tool.dll",
        )}
        expected = dict(known["stock"])
        expected["render-test-tool.dll"] = (
            digest(stock / "render-test-tool.dll") if mode == "reference" else binaries["render-test-tool.dll"]
        )
        if scheduled:
            expected.update({"slang-test.exe": binaries["slang-test.exe"],
                             "test-server.exe": known["build"]["test-server.exe"]})
        if any(identities[name] != expected[name] for name in identities):
            raise ValueError("Unexpected runner, worker or test module")
        fixture = Path(tempfile.mkdtemp(prefix="slang-gpu-placement-")) / "suite"
        stage(PROJECT.parent / "slang", fixture)
        cache = arm / "cache"
        cache.mkdir()
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("SLANG_CPP_", "SLANG_GPU_CACHE_", "SLANG_FAULT_"))
               and k not in ("SLANG_RUN_SPIRV_VALIDATION", "SLANG_USE_SPV_SOURCE_LANGUAGE_UNKNOWN",
                             "SLANG_DISABLE_AVX512", "VK_INSTANCE_LAYERS")}
        env["PATH"] = str(sdk) + os.pathsep + env["PATH"]
        overrides = {} if mode == "reference" else {"SLANG_GPU_CACHE_TRACE_DIR": str(cache)}
        command = [str(sdk / "slang-test.exe"), "-use-test-server", "-server-count", str(n)]
        if scheduled:
            history = corrected.parent / "production-trial/v3/resources-default-8/history.json"
            assert digest(history) == read(full / "plan.json")["history_sha256"]
            command += ["-test-schedule-history", str(history)]
            overrides.update(SLANG_CPP_EVENTS=str(arm / "events.jsonl"),
                             SLANG_CPP_DEVICE_PERMITS=str(n if mode == "unrestricted" else 2),
                             SLANG_CPP_PIN_DEVICE_WORKERS="1" if mode == "fixed" else "0")
        command.extend(PREFIXES)
        env.update(overrides)
        logical = read(full / "plan.json")["logical"]["8"]
        mask = sum(1 << cpu for cpu in logical)
        save(arm / "protocol.json", dict(command=command, mode=mode, servers=n, rep=rep,
             logical=logical, mask=hex(mask), fixture=str(fixture), env=overrides, binaries=identities))
        print("Starting GPU placement", arm.name, flush=True)
        measure(fixture, arm / "run", command, affinity=mask, deadline_s=1800, env=env)
    r = read(arm / "run.json")
    p = read(arm / "protocol.json")
    if (r["command"] != p["command"] or r["job_affinity_mask"] != p["mask"]
        or r["coordinator_affinity_mask"] != p["mask"] or r["remaining_after_cleanup"]
        or r.get("supervisor_intervention") or r["verified_tree_empty_s"] is None):
        raise ValueError(f"Invalid allocation or cleanup at {arm}")
    rows = ledger(arm)
    valid = cases(full / "arms/release-default-8c-8s-stock/cases.jsonl")
    expected_cases = {k for k in valid if k.startswith(PREFIXES)}
    selection = dict(missing=sorted(expected_cases - rows.keys()),
                     unexpected=sorted(rows.keys() - expected_cases))
    cache = None if mode == "reference" else cache_metrics(arm / "cache")
    faults, gpu_slots, gpu_worker_pids = [], set(), set()
    audit = None
    if scheduled:
        trace = ScheduleAudit(n, n if mode == "unrestricted" else 2)
        gpu_cases = set()
        with (arm / "events.jsonl").open(encoding="utf-8") as stream:
            for e in map(json.loads, stream):
                trace.observe(e)
                if e["event"] == "manifest" and e["device_group"]:
                    gpu_cases.add(e["case"])
                if e["event"] == "admitted" and trace.device[e["group"]]:
                    gpu_slots.add(e["slot"])
                if e["event"] == "dispatch" and e["case"] in gpu_cases:
                    gpu_worker_pids.add(e["pid"])
                if e["event"] in ("worker_fault", "shutdown_fault", "output_error", "unresolved"):
                    faults.append(e)
        audit = trace.finish(set(rows))
        if mode == "fixed" and not gpu_slots.issubset({0, 1}):
            raise ValueError("GPU group admitted outside fixed owner slots")
    samples = read(arm / "run.workers.json")
    total_cpu = r["tree_user_cpu_s"] + r["tree_kernel_cpu_s"]
    result = dict(mode=mode, servers=n, rep=rep, wall_s=r["parent_wall_s"],
                  mean_cores=total_cpu/r["parent_wall_s"], tree_peak_gib=r["peak_job_commit_bytes"]/2**30,
                  vram=device_memory(samples), cases=read(arm / "cases-summary.json"), selection=selection,
                  gpu_slots=sorted(gpu_slots), gpu_worker_pids=sorted(gpu_worker_pids),
                  graphics_pids_outside_device_groups=sorted(set(cache["graphics_pids"]) - gpu_worker_pids)
                      if scheduled else None,
                  cache=cache, schedule=audit, faults=faults, exit=r["exit_code"],
                  grace=r["survivors"], remaining=r["remaining_after_cleanup"],
                  stock_rpc=stock_rpc_diagnostics((arm / "run.log").read_text(encoding="utf-8", errors="replace")))
    save(arm / "result.json", result)
    print("Finished GPU placement", arm.name, round(result["wall_s"], 2),
          "peak graphics entries", cache["peak_graphics_entries"] if cache else "untraced", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "corrected", "full", "harness"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    a = p.parse_args()
    sys.path.insert(0, str(a.harness))
    from host_lock import local_experiment
    from stage import stage
    import time

    while not (a.root / "build/binaries.json").exists():
        time.sleep(10)
    # Reverse both the cap and mode order on the second pass.
    for rep, counts in ((1, (8, 16)), (2, (16, 8))):
        for n in counts:
            with local_experiment():
                if rep == 1:
                    run_arm(a.root, a.corrected, a.full, n, rep, "reference", stage)
                for mode in (MODES if rep == 1 else reversed(MODES)):
                    run_arm(a.root, a.corrected, a.full, n, rep, mode, stage)
