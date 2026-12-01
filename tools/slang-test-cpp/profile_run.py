"""Summarize measured group admission, service, CPU occupancy and a feasible same-cost schedule."""
import argparse
from collections import Counter, defaultdict
import heapq
import json
from pathlib import Path

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def cpu_bins(samples, metrics):
    bins = defaultdict(Counter)
    last = cpu = 0.0
    for row in samples:
        t = row["t_s"]
        if t <= last:
            continue
        rate = (row["tree_cpu_s"] - cpu) / (t - last)
        values = {k: row[k] for k in ("worker_running", "worker_cpu_active_interval")}
        values["cores"] = rate
        while last < t:
            i = int(last // 5)
            stop = min(t, (i + 1) * 5)
            for key, v in values.items():
                bins[i][key] += v * (stop - last)
            bins[i]["seconds"] += stop - last
            last = stop
        cpu = row["tree_cpu_s"]
    return [dict(t=i * 5 + b["seconds"] / 2, seconds=b["seconds"],
                 **{k: v / b["seconds"] for k, v in b.items() if k != "seconds"}) for i, b in bins.items()]

def phase(group):
    return group.split("/", 1)[0] if group.startswith(("slang-unit-test-tool/", "gfx-unit-test-tool/")) else "files"

def feasible(jobs, slots, permits):
    # Replay measured arrival times and nonpreemptive service costs. Longest-ready-first is
    # a feasible comparison, while the separate load and chain bounds constrain the optimum.
    start = min(j["ready"] for j in jobs)
    arrivals = sorted(jobs, key=lambda j: j["ready"])
    running, waiting, held = [], [], set()
    now, devices, i, serial = start, 0, 0, 0
    while i < len(arrivals) or waiting or running:
        while running and running[0][0] <= now:
            _, _, job = heapq.heappop(running)
            held.difference_update(job["keys"])
            devices -= job["device"]
        while i < len(arrivals) and arrivals[i]["ready"] <= now:
            waiting.append(arrivals[i])
            i += 1
        while len(running) < slots:
            eligible = [j for j in waiting if not held.intersection(j["keys"])
                        and (not j["device"] or devices < permits)]
            if not eligible:
                break
            job = max(eligible, key=lambda j: j["cost"])
            waiting.remove(job)
            serial += 1
            heapq.heappush(running, (now + job["cost"], serial, job))
            held.update(job["keys"])
            devices += job["device"]
        times = ([arrivals[i]["ready"]] if i < len(arrivals) else []) + ([running[0][0]] if running else [])
        if times:
            now = min(times)
        elif waiting:
            raise ValueError("unschedulable group")
    return now - start

def summarize(directory):
    run, protocol = read(directory / "run.json"), read(directory / "protocol.json")
    slots, permits = protocol["worker_ceiling"], protocol["gpu_ceiling"]
    bins = cpu_bins(read(directory / "run.activity.json"), run)
    elapsed = run["parent_wall_s"]
    metrics = dict(elapsed_s=elapsed, mean_cores=(run["tree_kernel_cpu_s"] + run["tree_user_cpu_s"])/elapsed,
                   observed_s=sum(b["seconds"] for b in bins),
                   seconds_at_95pct_of_eight=sum(b["seconds"] for b in bins if b["cores"] >= 7.6),
                   bins=bins)
    trace = directory / "events.jsonl"
    if not trace.exists():
        return metrics
    device = {}
    ready, active, groups = {}, {}, []
    dispatches, in_flight = [], set()
    last, request_seconds = 0, 0
    half = first_completion = None
    faults = Counter()
    admissions = {}
    timeline = []
    with trace.open() as stream:
        for line in stream:
            e = json.loads(line)
            t = e["us"] * 1e-6
            request_seconds += (t-last) * len(in_flight)
            last = t
            kind, group = e["event"], e.get("group")
            if kind == "manifest":
                device[group] = e.get("device_group", False)
            elif kind == "queued":
                ready[group] = t
                timeline.append((t, kind, group))
            elif kind == "admitted":
                active[group] = dict(group=group, ready=ready.pop(group), start=t,
                                     device=device.get(group, False), keys=e.get("reservations", []))
                admissions[group] = active[group]
                timeline.append((t, kind, group))
            elif kind == "group_done":
                j = active.pop(group)
                j.update(end=t, cost=t-j["start"])
                groups.append(j)
                timeline.append((t, kind, group))
            elif kind == "dispatch":
                if e["request"] in in_flight:
                    raise ValueError("duplicate request")
                in_flight.add(e["request"])
                dispatches.append(t)
                if half is None and len(in_flight) >= (slots + 1) // 2:
                    half = t
            elif kind in ("ack", "worker_fault", "output_error"):
                in_flight.discard(e["request"])
                if kind == "worker_fault":
                    faults[e["fault"]] += 1
                elif kind == "output_error":
                    faults["output freshness"] += 1
            elif kind == "disposition" and first_completion is None:
                first_completion = t
    if ready or active or in_flight:
        raise ValueError("incomplete trial trace")
    stats = {}
    for ph in sorted({phase(j["group"]) for j in groups}):
        rows = [j for j in groups if phase(j["group"]) == ph]
        paths = Counter()
        for j in rows:
            for k in j["keys"]:
                paths[k] += j["cost"]
        lower = max(sum(j["cost"] for j in rows) / slots, max(j["cost"] for j in rows),
                    sum(j["cost"] for j in rows if j["device"]) / permits,
                    max(paths.values(), default=0))
        stats[ph] = dict(groups=len(rows), span_s=max(j["end"] for j in rows)-min(j["ready"] for j in rows),
                         lower_bound_s=lower, feasible_s=feasible(rows, slots, permits))
    eligible_idle = 0
    waiting, busy, held, devices, prev = set(), set(), set(), 0, 0
    for t, kind, g in timeline:
        if len(busy) < slots and waiting:
            count = sum(not held.intersection(admissions[k]["keys"]) and
                        (not admissions[k]["device"] or devices < permits) for k in waiting)
            eligible_idle += (t-prev) * min(count, slots-len(busy))
        if kind == "queued":
            waiting.add(g)
        elif kind == "admitted":
            waiting.remove(g)
            busy.add(g)
            held.update(admissions[g]["keys"])
            devices += admissions[g]["device"]
        else:
            busy.remove(g)
            held.difference_update(admissions[g]["keys"])
            devices -= admissions[g]["device"]
        prev = t
    pre = [j for j in groups if protocol["suite"] == "default" and j["group"].startswith("tests/")
           and j["group"] < "tests/neural/"]
    metrics.update(first_dispatch_s=min(dispatches, default=None), first_disposition_s=first_completion,
                   half_slots_in_rpc_s=half, native_request_slot_s=request_seconds, faults=dict(faults),
                   eligible_idle_slot_s=eligible_idle, phases=stats,
                   pre_neural_groups=len(pre), pre_neural_finished_s=max((j["end"] for j in pre), default=None))
    (directory / "history.json").write_text(json.dumps({j["group"]: j["cost"] for j in groups}, sort_keys=True))
    return metrics

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    args = p.parse_args()
    stats = summarize(args.directory)
    (args.directory / "profile.json").write_text(json.dumps(stats, indent=2))
    print({k:v for k,v in stats.items() if k != "bins"})
