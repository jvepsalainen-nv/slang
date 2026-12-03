"""Compare occupied scheduler slots with Windows Job Object CPU time on the same timeline."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

from phase_model import replay
from profile_run import phase


def read(path):
    return json.loads(path.read_bytes())


def jobs_and_events(directory, launch):
    events, jobs = [], []
    manifest, pending = {}, {}
    requests, rpc_bins = {}, Counter()
    with (directory / "events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            kind, group = row["event"], row.get("group")
            t = (row["run"] - launch) / 1e9 + row["us"] / 1e6
            if kind == "dispatch":
                key = row["request"]
                if key in requests:
                    raise ValueError(f"Duplicate in-flight request {key}")
                requests[key] = t
            elif kind in ("ack", "output_error", "worker_fault"):
                begin = requests.pop(row["request"], None)
                if begin is None:
                    # A failed spawn or oversized outbound frame can precede dispatch.
                    if kind != "worker_fault":
                        raise ValueError(f"Terminal event without dispatch: {row}")
                else:
                    while begin < t:
                        bin_id = int(begin // 5)
                        stop = min(t, (bin_id + 1) * 5.)
                        rpc_bins[bin_id] += stop-begin
                        begin = stop
            elif kind == "manifest":
                manifest[group] = (row["device_group"], phase(group) + (" retry" if row["retry"] else ""))
            elif kind in ("queued", "admitted", "group_done"):
                if kind == "queued":
                    if group in pending:
                        raise ValueError(f"Two pending groups named {group}")
                    pending[group] = len(jobs)
                    device, ph = manifest[group]
                    jobs.append(dict(ready=t, device=device, phase=ph))
                index = pending[group]
                job = jobs[index]
                if kind == "admitted":
                    job.update(start=t, keys=set(row["reservations"]))
                elif kind == "group_done":
                    job.update(end=t, cost=t-job["start"])
                    del pending[group]
                events.append((t, kind, index))
    if pending or requests or not jobs:
        raise ValueError(f"Incomplete scheduler trace in {directory}")
    return jobs, events, rpc_bins


def summarize(directory):
    protocol, run = (read(directory / name) for name in ("protocol.json", "run.json"))
    slots = protocol.get("server_limit") or protocol["worker_ceiling"]
    cores = protocol["physical_cores"]
    permits = protocol.get("gpu_ceiling", slots)
    wall = run["parent_wall_s"]
    cpu = run["tree_kernel_cpu_s"] + run["tree_user_cpu_s"]
    jobs, events, rpc_bins = jobs_and_events(directory, run["launch_utc_ns"])
    rates = []
    prev_t = prev_cpu = 0.
    for row in [*read(directory / "run.activity.json"), dict(t_s=wall, tree_cpu_s=cpu)]:
        t, usage = row["t_s"], row["tree_cpu_s"]
        if t <= prev_t or usage < prev_cpu:
            raise ValueError(f"Invalid CPU sample in {directory}")
        rates.append((t, (usage - prev_cpu) / (t - prev_t)))
        prev_t, prev_cpu = t, usage

    states, bins = defaultdict(Counter), defaultdict(Counter)
    waiting, active, held = set(), set(), set()
    devices = sample = 0
    prev = 0.
    for t, kind, index in [*events, (wall, "end", None)]:
        if not prev <= t <= wall:
            raise ValueError(f"Trace clock outside parent interval in {directory}: {prev}, {t}, {wall}")
        if t > prev:
            if len(active) == slots:
                state = "all_slots_assigned"
            elif not waiting:
                state = "free_no_queued_group"
            elif any(not jobs[i]["keys"].intersection(held) and
                     (not jobs[i]["device"] or devices < permits) for i in waiting):
                state = "free_with_eligible_group"
            else:
                state = "free_with_blocked_groups"
            while prev < t:
                bin_id = int(prev // 5)
                end, rate = rates[sample]
                stop = min(t, end, (bin_id + 1) * 5.)
                dt = stop-prev
                for bucket in (states[state], bins[bin_id]):
                    bucket.update(wall_s=dt, cpu_s=dt*rate, slot_s=dt*len(active))
                prev = stop
                if prev == end:
                    sample += 1
        if kind == "end":
            break
        job = jobs[index]
        if kind == "queued":
            waiting.add(index)
        elif kind == "admitted":
            waiting.remove(index)
            if held.intersection(job["keys"]) or len(active) >= slots or job["device"] and devices >= permits:
                raise ValueError("Resource conflict in recorded admissions")
            held.update(job["keys"])
            devices += job["device"]
            active.add(index)
        else:
            active.remove(index)
            held.difference_update(job["keys"])
            devices -= job["device"]
    service = sum(j["cost"] for j in jobs)
    for field, expected in (("slot_s", service), ("cpu_s", cpu), ("wall_s", wall)):
        if not math.isclose(sum(s[field] for s in states.values()), expected, abs_tol=1e-5):
            raise ValueError(f"Unreconciled {field}")
    for state in states.values():
        state["unused_core_s"] = state["wall_s"] * cores - state["cpu_s"]
    for bin_id, bucket in bins.items():
        bucket["rpc_s"] = rpc_bins[bin_id]
        if bucket["rpc_s"] > slots * bucket["wall_s"] + 1e-5:
            raise ValueError("Too many concurrent native requests")
    phases = {}
    for name in sorted({j["phase"] for j in jobs}):
        subset = [j for j in jobs if j["phase"] == name]
        start = min(j["ready"] for j in subset)
        finish = max(j["end"] for j in subset)
        paths = Counter()
        for job in subset:
            for key in job["keys"]:
                paths[key] += job["cost"]
        lower = max(sum(j["cost"] for j in subset)/slots, max(j["cost"] for j in subset),
                    sum(j["cost"] for j in subset if j["device"])/permits, max(paths.values(), default=0.))
        floor = max(lower, max(j["ready"]+j["cost"]-start for j in subset))
        phases[name] = dict(start_s=start, end_s=finish, observed_s=finish-start,
                            occupied_slots=sum(j["cost"] for j in subset)/(finish-start),
                            resource_floor_s=lower, measured_release_floor_s=floor,
                            feasible_same_releases_s=replay(subset, slots, permits, False))
    ordered = sorted(phases.values(), key=lambda p:p["start_s"])
    if any(a["end_s"] > b["start_s"] for a,b in zip(ordered, ordered[1:])):
        raise ValueError("Overlapping scheduler phases")
    return dict(arm=directory.parent.name if directory.name in ("primary","t4-only") else directory.name,
                invocation=directory.name, cores=cores, slots=slots, wall_s=wall, cpu_s=cpu,
                mean_cores=cpu/wall, mean_assigned_slots=service/wall, mean_in_flight_rpcs=sum(rpc_bins.values())/wall,
                cpu_floor_s=cpu/cores, phase_floor_s=sum(p["resource_floor_s"] for p in ordered),
                seconds_at_95pct_cpu=sum(b["wall_s"] for b in bins.values() if b["cpu_s"]>=.95*cores*b["wall_s"]),
                states=dict(states), phases=phases, five_second_bins=list(bins.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("directories", nargs="+", type=Path)
    args = parser.parse_args()
    results = [summarize(path) for path in args.directories]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2), encoding="utf-8")
