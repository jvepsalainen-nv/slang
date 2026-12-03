"""Verify the local Windows CI selections and compare test-server caps and coordinators."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
import re
from pathlib import Path
from statistics import median

from archive_evidence import bundle, digest
from blocking_outputs import single_export_layout
from profile_run import phase
from replay_trial_review import inspect_native, read, save
from source_read_review import normalize_sdk_path
from verify_schedule import ScheduleAudit


def cases(path):
    with path.open(encoding="utf-8") as stream:
        return {r["case"]: r for r in map(json.loads, stream)}


def device_memory(samples):
    used = [s["nvidia"][0]["vram_used_bytes"] for s in samples if s.get("nvidia")
            and s["nvidia"][0].get("vram_used_bytes") is not None]
    return dict(sample_count=len(used), peak_gib=max(used) / 2**30 if used else None,
                above_sampled_t4_capacity=sum(value > 15360 * 2**20 for value in used))


def inspect_part(part):
    protocol = read(part / "protocol.json")
    run = read(part / "run.json")
    rows = cases(part / "cases.jsonl")
    summary = read(part / "cases-summary.json")
    if summary["unique"] != len(rows) or not rows or run["command"] != protocol["command"]:
        raise ValueError(f"Missing cases or different invocation at {part}")
    mask = hex(sum(1 << logical for logical in protocol["logical"]))
    if mask != run["job_affinity_mask"] or mask != run["coordinator_affinity_mask"] or mask != protocol["mask"]:
        raise ValueError(f"Unexpected affinity at {part}")
    workers = read(part / "run.workers.json")
    gpu = [s["nvidia"][0]["gpu_busy_percent"] for s in workers if s.get("nvidia")
           and s["nvidia"][0].get("gpu_busy_percent") is not None]
    audit = None
    faults = Counter()
    replays = 0
    phase_stats = {}
    retried_files = set()
    deferred_files = [name for name, row in rows.items()
                      if not name.endswith(".internal") and "pending-failure" in row["reports"]]
    console = (part / "run.log").read_text(encoding="utf-8", errors="replace")
    accepted = [int(n) for n in re.findall(r"^Retrying (\d+) failed tests\.\.\.",console,re.M)]
    declined = [int(n) for n in re.findall(r"^Too many failed tests for retry\((\d+)\)",console,re.M)]
    if protocol["side"] == "prototype":
        limit = protocol["server_limit"]
        sched = ScheduleAudit(limit, limit)
        starts = {}
        groups = defaultdict(list)
        with (part / "events.jsonl").open(encoding="utf-8") as events:
            for event in map(json.loads, events):
                sched.observe(event)
                kind = event["event"]
                if kind == "admitted":
                    starts[event["slot"]] = event["us"]
                elif kind == "group_done":
                    start = starts.pop(event["slot"])
                    groups[phase(event["group"])].append(dict(group=event["group"], begin_s=start / 1e6,
                        end_s=event["us"] / 1e6, seconds=(event["us"] - start) / 1e6))
                if kind in ("worker_fault", "shutdown_fault", "output_error", "unresolved"):
                    faults[(kind, event.get("fault", ""))] += 1
                if kind == "dispatch" and event["attempt"] == 2 and not event["case"].endswith(".internal"):
                    retried_files.add(event["case"])
                if kind == "dispatch" and event["replay"]:
                    replays += 1
        audit = sched.finish(set(rows))
        for name, entries in groups.items():
            duration = max(g["end_s"] for g in entries) - min(g["begin_s"] for g in entries)
            service = sum(g["seconds"] for g in entries)
            phase_stats[name] = dict(groups=len(entries), admitted_span_s=duration, group_seconds=service,
                mean_occupied_slots=service / duration if duration else None,
                longest_groups=sorted(entries, key=lambda g: g["seconds"], reverse=True)[:12])
    for name, info in read(part / "programs.json").items():
        if digest(part / "native-programs" / name) != info["raw_sha256"]:
            raise ValueError(f"Program changed after capture at {part / name}")
    cpu = run["tree_user_cpu_s"] + run["tree_kernel_cpu_s"]
    wall = run["parent_wall_s"]
    return dict(part=part.name, wall_s=wall, tree_cpu_s=cpu, coordinator_cpu_s=run["parent_cpu_s"],
                job_processes=run["processes"], user_s=run["tree_user_cpu_s"],
                kernel_s=run["tree_kernel_cpu_s"], mean_cores=cpu / wall,
                cpu_percent_of_allocation=100 * cpu / (wall * protocol["physical_cores"]),
                peak_commit_gib=run["peak_job_commit_bytes"] / 2**30, exit=run["exit_code"],
                survivors_at_grace=run["survivors"], remaining=run["remaining_after_cleanup"],
                supervisor=run.get("supervisor_intervention"), cases=summary, schedule=audit, phases=phase_stats,
                file_retry=dict(console_retried=accepted,console_declined=declined,deferred_files=len(deferred_files),
                                second_attempt_rpc_cases=sorted(retried_files) if audit else None),
                transport_replays=replays if audit else None,
                faults=[dict(kind=k, fault=f, count=n) for (k, f), n in sorted(faults.items())],
                gpu_samples=len(gpu), gpu_median_percent=median(gpu) if gpu else None,
                gpu_peak_percent=max(gpu, default=None), device_memory=device_memory(workers),
                runner=protocol["runner"], worker=protocol["worker"],
                revision=protocol["revision"], launch_ns=run["launch_utc_ns"],
                empty_ns=run["launch_utc_ns"] + round(run["verified_tree_empty_s"] * 1e9))


def compare_programs(left, right):
    inventories = [read(p / "programs.json") for p in (left, right)]
    changes = []
    for name in sorted(inventories[0].keys() | inventories[1].keys()):
        signatures = [inv.get(name, {}).get("raw_sha256") for inv in inventories]
        if signatures[0] == signatures[1]:
            continue
        normalized = [inv.get(name, {}).get("normalized_sha256") for inv in inventories]
        equivalent = normalized[0] is not None and normalized[0] == normalized[1]
        if not equivalent and all(signatures):
            try:
                layout = [single_export_layout((p / "native-programs" / name).read_bytes())
                          for p in (left, right)]
                equivalent = layout[0]["normalized_sha256"] == layout[1]["normalized_sha256"]
            except (KeyError, OSError, ValueError):
                pass
        changes.append(dict(name=name, sha256=signatures, equivalent=equivalent))
    return dict(counts=[len(i) for i in inventories], changed=changes)


def compare_pair(left, right, arms, differences):
    comparison = {}
    for part in arms[left.name]["passes"]:
        a = left / part
        b = right / part
        controls = [read(p / "protocol.json") for p in (a, b)]
        for field in ("revision", "logical", "config", "tier", "env"):
            if controls[0][field] != controls[1][field]:
                raise ValueError(f"Unmatched {field} in {a} and {b}")
        ledgers = [cases(p / "cases.jsonl") for p in (a, b)]
        counts = Counter()
        for name in sorted(ledgers[0].keys() | ledgers[1].keys()):
            x, y = [ledger.get(name) for ledger in ledgers]
            if x == y:
                continue
            reasons = ([f for f in ("first", "final", "final_reports", "reports") if x[f] != y[f]]
                       if x and y else ["right_only" if y else "left_only"])
            counts.update(reasons)
            differences.write(json.dumps(dict(left=left.name, right=right.name, part=part,
                case=name, reasons=reasons, left_case=x, right_case=y)) + "\n")
        comparison[part] = dict(differences=dict(counts), programs=compare_programs(a, b))
    lwall, rwall = [arms[p.name]["wall_s"] for p in (left, right)]
    inventories = [read(p / "replay-sessions.json") for p in (left, right)]
    recordings = [Counter((r["root"], tuple(sorted(r["fixture_and_sdk_members"].items()))) for r in inv)
                  for inv in inventories]
    return dict(left=left.name, right=right.name, saved_s=lwall-rwall,
                replay_counts=[len(inv) for inv in inventories], matched_replays=sum((recordings[0] & recordings[1]).values()),
                reduction_percent=100 * (lwall-rwall) / lwall, parts=comparison)


def report(root, dest, existing_intervals, known_damage):
    dest.mkdir(parents=True, exist_ok=True)
    arms = {}
    intervals = list(read(existing_intervals)["runs"])
    archives = []
    examples = read(known_damage)["examples"]
    damaged = {(r["stream.bin"], r["index.bin"]): name for name, r in examples.items()}
    for arm in sorted((root / "arms").iterdir()):
        summary = read(arm / "summary.json")
        parts = {p["part"]: inspect_part(arm / p["part"]) for p in summary["passes"]}
        wall = sum(v["wall_s"] for v in parts.values())
        if abs(wall - summary["wall_s"]) > 1e-6:
            raise ValueError(f"Summary duration changed at {arm}")
        protocol = read(arm / "primary/protocol.json")
        fixture = Path(protocol["fixture"])
        sdk = Path(protocol["command"][0]).parent
        roots = [r for r in (".slang-replays", ".slang-replays-test", ".slang-replays-fs-test")
                 if (fixture / r).is_dir()]
        sessions = inspect_native(fixture, damaged, {}, roots)
        protocol["runtime_binaries"] = {"slang-glslang.dll": digest(sdk / "slang-glslang.dll")}
        normalize_sdk_path(protocol, fixture, sessions)
        save(arm / "replay-sessions.json", sessions)
        arms[arm.name] = dict(passes=parts, wall_s=wall, mean_cores=sum(p["tree_cpu_s"] for p in parts.values()) / wall,
                              final_fixture_recordings=len(sessions),
                              recording_issues=[s["directory"] for s in sessions if s["issue"] or s["known_damage"]],
                              peak_commit_gib=max(p["peak_commit_gib"] for p in parts.values()))
        intervals.extend(dict(arm=f"{arm.name}/{name}", source="ci", launch_ns=p["launch_ns"],
                              empty_ns=p["empty_ns"]) for name, p in parts.items())
        files = [p for p in arm.rglob("*") if p.is_file() and p.name != "run.activity-live.jsonl"]
        archives.append(bundle(dest / (arm.name + ".zip"), files, arm))
    comparisons = []
    with gzip.open(dest / "case-differences.jsonl.gz", "wt", encoding="utf-8") as stream:
        def compare(left, right):
            comparisons.append(compare_pair(root / "arms" / left, root / "arms" / right, arms, stream))
        for config in ("release", "debug"):
            prefix = config + "-nogpu-4c-"
            for n in (4, 8):
                compare(prefix + f"{n}s-stock", prefix + f"{n}s-prototype")
            for side in ("stock", "prototype"):
                compare(prefix + "8s-" + side, prefix + "4s-" + side)
        compare("release-t4-8c-8s-stock", "release-t4-8c-8s-prototype")
    intervals.sort(key=lambda i: i["launch_ns"])
    gap = min((b["launch_ns"] - a["empty_ns"]) / 1e9 for a, b in zip(intervals, intervals[1:]))
    if gap <= 0 or len(arms) != 10:
        raise ValueError(f"Overlap or incomplete CI comparison: {gap=}, arms={len(arms)}")
    save(dest / "local-results.json", dict(arms=arms, comparisons=comparisons, archives=archives))
    save(dest / "local-intervals.json", dict(min_gap_s=gap, runs=intervals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "dest", "existing_intervals", "known_damage"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    report(args.root.resolve(), args.dest.resolve(), args.existing_intervals.resolve(), args.known_damage.resolve())
