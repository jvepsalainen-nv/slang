"""Audit generated-suite read-ahead trials and compare the same ordered file groups."""
import argparse
from bisect import bisect_left
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

from archive_evidence import bundle, digest
from layout_literal import compare as pointer_compare
from replay_trial_review import inspect_arm, read, save
from results import compare_console_signals
from trace_analysis import inspect_window, trace_rows
from verify_measurements import executable_products


def normalize_sdk_path(protocol, fixture, sessions):
    dll = Path(protocol["command"][0]).parent / "slang-glslang.dll"
    assert digest(dll) == protocol["runtime_binaries"][dll.name]
    path_bytes = str(dll).encode("utf-8")
    blob = hashlib.sha1(path_bytes).hexdigest()
    member = "files/" + blob
    matches = []
    for session in sessions:
        members = session["normalized_members"].copy()
        session["fixture_and_sdk_members"] = members
        if member not in members:
            continue
        folder = fixture/session["root"]/session["directory"]
        stream = (folder/"stream.bin").read_bytes()
        assert (folder/member).read_bytes() == path_bytes
        assert b"GlobalSessionProxy::getDownstreamCompilerPath" in stream and stream.count(blob.encode()) == 1
        matches.append(dict(directory=session["directory"], blob=blob, path=str(dll),
                            dll_sha256=protocol["runtime_binaries"][dll.name]))
        del members[member]
        members["files/<glslang-dll-path>"] = hashlib.sha256(b"<glslang-dll-path>").hexdigest()
        members["stream.bin"] = hashlib.sha256(stream.replace(blob.encode(),b"<glslang-dll-path>")).hexdigest()
    return matches


def phase_metrics(arm, slots):
    run = read(arm/"run.json")
    samples = read(arm/"run.activity.json")
    times = [0.] + [r["t_s"] for r in samples]
    totals = [0.] + [r["tree_cpu_s"] for r in samples]
    gpu = read(arm/"run.workers.json")
    def cpu(t):
        i = bisect_left(times, t)
        if times[i] == t:
            return totals[i]
        fraction = (t-times[i-1]) / (times[i]-times[i-1])
        return totals[i-1] + fraction*(totals[i]-totals[i-1])

    arrivals, paths, active, held, modules = [], [], {}, set(), {}
    discovery = None
    verified = 0
    for r in trace_rows(arm/"events.jsonl"):
        t = (r["run"]-run["launch_utc_ns"])/1e9 + r["us"]/1e6
        event = r["event"]
        if event == "discovery_complete" and discovery is None:
            discovery = t
        if event == "queued" and discovery is None:
            arrivals.append(t)
            paths.append(r["group"])
        if event == "admitted":
            keys = set(r["reservations"])
            assert held.isdisjoint(keys) and r["slot"] not in active
            active[r["slot"]] = (r["group"], keys)
            held.update(keys)
            assert len(active) <= slots and r["device_groups"] <= slots
        elif event == "group_done":
            group, keys = active.pop(r["slot"])
            assert group == r["group"]
            held.difference_update(keys)
        elif event == "module_produced":
            modules[r["path"]] = r["sha1"]
        elif event == "module_input_verified":
            assert modules[r["path"]] == r["expected_sha1"] == r["observed_sha1"]
            verified += 1
    assert not active and not held and discovery and len(arrivals) >= 2000

    def window(a, b):
        w = inspect_window(arm, a, b)
        samples = [v["nvidia"][0]["gpu_busy_percent"] for v in gpu if a <= v["t_s"] < b and v["nvidia"]]
        return dict(start_s=a, end_s=b, duration_s=b-a, mean_cores=(cpu(b)-cpu(a))/(b-a),
                    mean_inflight=w["total_native_slot_s"]/(b-a),
                    queue_empty_s=w["queue_depth_seconds"].get(0, 0), gpu_busy_samples_percent=samples)
    # With linear interpolation of cumulative sampled CPU, a minimum is attained
    # at a sample boundary on either edge of the rolling window, or a phase edge.
    def lowest_15s(start, end):
        high = end-15
        assert high >= start
        starts = [start, high] + [v for t in times for v in (t,t-15) if start < v < high]
        worst = min(starts, key=lambda a: cpu(a+15)-cpu(a))
        return window(worst, worst+15)
    fixed = {4:50, 8:35, 16:30}[slots]
    order = hashlib.sha256("\n".join(paths).encode()).hexdigest()
    return dict(initial_groups=len(paths), order_sha256=order, discovery_complete_s=discovery,
                verified_module_inputs=verified, final_2000_arrivals=window(arrivals[-2000], arrivals[-1]),
                lowest_file_15s=lowest_15s(arrivals[0],arrivals[-1]),
                lowest_interior_15s=lowest_15s(5,run["parent_wall_s"]-5),
                historical_clock_15s=window(fixed,fixed+15))


def main(evidence, repo, out):
    from output_audit import normalized, retained_files, staged_blobs
    out.mkdir(parents=True, exist_ok=True)
    examples = read((Path(__file__).resolve().parents[1] / "slang-test-cpp" / "review")/"outputs/generated-fixture/primary-replay-matches.json")["examples"]
    damage = {(v["stream.bin"],v["index.bin"]):k for k,v in examples.items()}
    tracked = None
    test_products = executable_products(repo)
    intervals = []
    summary = {}
    for slots in (4,8,16):
        rows, arms, fixtures, outputs, sessions, protocols = {}, {}, {}, {}, {}, {}
        pairs = {}
        for side in ("stock","serial","prototype"):
            arm = arms[side] = evidence/f"generated-{slots}-r1-{side}"
            protocol, run = read(arm/"protocol.json"), read(arm/"run.json")
            protocols[side] = protocol
            assert protocol["worker_ceiling"] == protocol["gpu_ceiling"] == slots
            assert protocol["physical_cores"] == 8 and protocol["mask"] == run["job_affinity_mask"] == "0xc03c03"
            assert run["remaining_after_cleanup"] == 0
            launch = run["launch_utc_ns"]
            intervals.append((launch,launch+round(1e9*run["verified_tree_empty_s"]),arm.name))
            fixture = fixtures[side] = Path(protocol["fixture"])
            row = rows[side] = inspect_arm(arm, damage, {})
            if side != "stock":
                row["read_phase"] = phase_metrics(arm, slots)
            if tracked is None:
                tracked = staged_blobs(repo, protocol["revision"], "docs/generated/tests")
            outputs[side] = retained_files(fixture, "docs/generated/tests", tracked)
            sessions[side] = read(arm/"replay-sessions.json")
            row["sdk_path_recordings"] = normalize_sdk_path(protocol, fixture, sessions[side])
            save(arm/"replay-sessions.json", sessions[side])
            files = [arm/n for n in ("protocol.json","run.json","run.log","run.activity.json","run.workers.json",
                     "cases.jsonl","cases-summary.json","replay-sessions.json","events.jsonl") if (arm/n).is_file()]
            row["archive"] = bundle(out/(arm.name+".zip"),files,arm)
        assert rows["serial"]["read_phase"]["order_sha256"] == rows["prototype"]["read_phase"]["order_sha256"]
        assert len({r["dll_sha256"] for r in rows.values()}) == 1
        assert protocols["serial"]["history_sha256"] == protocols["prototype"]["history_sha256"]
        assert len({p["revision"] for p in protocols.values()}) == 1
        binaries = [p["runtime_binaries"] for p in protocols.values()]
        changed = sorted(name for name in set().union(*binaries) if len({b.get(name) for b in binaries}) > 1)
        assert set(changed) <= set(test_products) | {"slang-test-cpp.exe"}, changed
        for side in ("stock","serial"):
            left,right = outputs[side],outputs["prototype"]
            pair = pairs[side] = {}
            with gzip.open(out/f"{slots}-{side}-case-differences.jsonl.gz","wt",encoding="utf-8") as diffs:
                pair["cases"] = compare_console_signals(arms[side],arms["prototype"],diffs)
            counts = Counter()
            with gzip.open(out/f"{slots}-{side}-outputs.jsonl.gz","wt",encoding="utf-8") as report:
                for name in sorted(left.keys() | right.keys()):
                    a,b = left.get(name),right.get(name)
                    tag = "different"
                    if a == b:
                        tag = "identical"
                    elif a and b and a["change"] == b["change"] and a["change"] != "absent":
                        paths = [fixtures[s]/name for s in (side,"prototype")]
                        x = normalized(paths[0],fixtures[side])
                        if x is not None and x == normalized(paths[1],fixtures["prototype"]):
                            tag = "equivalent-text"
                        elif name.endswith("/embed-downstream-ir-spirv.slang-module"):
                            hashes = pointer_compare(paths)
                            if hashes[0]["sha256_with_pointer_zeroed"] == hashes[1]["sha256_with_pointer_zeroed"]:
                                tag = "equivalent-declaration-pointer"
                    counts[tag] += 1
                    report.write(json.dumps(dict(path=name,left=a,right=b,classification=tag))+"\n")
            pair["outputs"] = counts
            for field in ("members","normalized_members","fixture_and_sdk_members"):
                counts = [Counter((r["root"],tuple(sorted(r[field].items()))) for r in sessions[s]) for s in (side,"prototype")]
                pair[field+"_matched_recordings"] = (counts[0] & counts[1]).total()
        summary[str(slots)] = dict(arms=rows, comparisons=pairs, tracked_files=len(tracked),
                                   changed_sdk_files=changed)
        save(out/"results.json",summary)
    intervals.sort()
    assert all(prev[1] < cur[0] for prev,cur in zip(intervals,intervals[1:]))
    save(out/"intervals.json", [dict(arm=n, launch_utc_ns=a, empty_utc_ns=b) for a,b,n in intervals])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("evidence","repo","out","harness"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    args = p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        main(args.evidence,args.repo,args.out)
