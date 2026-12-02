"""Replay file and unit phases using measured group service times with bounded resources."""
from collections import Counter
import heapq
import json
from pathlib import Path
from profile_run import phase


def replay(jobs, slots, permits, release_all):
    start = min(j["ready"] for j in jobs)
    ordered = sorted(jobs, key=lambda j:j["ready"])
    i = active_devices = 0
    now = start
    active, held = [], set()
    ready = [[], []]
    while i < len(ordered) or any(ready) or active:
        while active and active[0][0] <= now:
            _, _, job = heapq.heappop(active)
            active_devices -= job["device"]
            held.difference_update(job["keys"])
        while i < len(ordered) and (release_all or ordered[i]["ready"] <= now):
            job = ordered[i]
            heapq.heappush(ready[job["device"]], (-job["cost"],i,job))
            i += 1
        deferred = [[], []]
        while len(active) < slots:
            choices = []
            for device, bucket in enumerate(ready):
                if device and active_devices >= permits:
                    continue
                while bucket and held.intersection(bucket[0][2]["keys"]):
                    deferred[device].append(heapq.heappop(bucket))
                if bucket:
                    choices.append((bucket[0][:2],device))
            if not choices:
                break
            _,device = min(choices)
            _,seq,job = heapq.heappop(ready[device])
            heapq.heappush(active,(now+job["cost"],seq,job))
            active_devices += device
            held.update(job["keys"])
        for bucket,blocked in zip(ready,deferred):
            for entry in blocked:
                heapq.heappush(bucket,entry)
        future = ([ordered[i]["ready"]] if i < len(ordered) else []) + ([active[0][0]] if active else [])
        if future:
            now = min(future)
        elif any(ready):
            raise ValueError("unreleasable resource")
    return now-start


def model(directory, out=None):
    protocol = json.loads((directory / "protocol.json").read_text())
    slots, permits = protocol["worker_ceiling"], protocol["gpu_ceiling"]
    catalogue, queued, active, groups = {}, {}, {}, []
    with (directory / "events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            e = json.loads(line)
            t, g, event = e["us"]/1e6, e.get("group"), e["event"]
            if event == "manifest":
                catalogue[g] = (e["device_group"], phase(g) + (" retry" if e["retry"] else ""))
            elif event == "queued":
                queued[g] = t
            elif event == "admitted":
                device, ph = catalogue[g]
                active[g] = dict(group=g, ready=queued.pop(g), start=t, device=device, phase=ph, keys=set(e["reservations"]))
            elif event == "group_done":
                j = active.pop(g)
                j.update(end=t, cost=t-j["start"])
                groups.append(j)
    assert not (active or queued)
    stats={}
    for ph in sorted(set(j["phase"] for j in groups)):
        jobs = [j for j in groups if j["phase"] == ph]
        paths = Counter()
        for job in jobs:
            for path in job["keys"]:
                paths[path] += job["cost"]
        start = min(j["ready"] for j in jobs)
        span = max(j["end"] for j in jobs)-start
        floor = max(sum(j["cost"] for j in jobs)/slots, max(j["cost"] for j in jobs),
                    sum(j["cost"] for j in jobs if j["device"])/permits, max(paths.values(), default=0))
        arrivals = max(floor, max(j["ready"]+j["cost"]-start for j in jobs))
        feasible = replay(jobs, slots, permits, False)
        all_ready = replay(jobs, slots, permits, True)
        stats[ph]=dict(groups=len(jobs),observed_s=span,resource_bound_s=floor,
                       observed_release_bound_s=arrivals, feasible_same_releases_s=feasible,
                       all_ready_feasible_s=all_ready,observed_minus_feasible_s=span-feasible)
        last_admission = max(j["start"] for j in jobs)
        last_release = max(j["ready"] for j in jobs)
        phase_done = max(j["end"] for j in jobs)
        stats[ph].update(last_enqueued_s=last_release, last_admitted_s=last_admission,
                         last_done_s=phase_done, drain_after_last_enqueue_s=phase_done-last_release,
                         drain_after_last_admission_s=phase_done-last_admission)
    pre = [j for j in groups if protocol["suite"]=="default" and j["group"].startswith("tests/") and j["group"]<"tests/neural/"]
    import hashlib
    initial = [j for j in pre if j["phase"] == "files"]
    workload = "\n".join(sorted(j["group"] for j in initial)).encode()
    report=dict(phases=stats,pre_neural_groups=len(initial), pre_neural_group_names_sha256=hashlib.sha256(workload).hexdigest(),
                pre_neural_initial_groups_done_s=max((j["end"] for j in initial),default=None),
                pre_neural_last_group_done_s=max((j["end"] for j in pre),default=None))
    if out is not None:
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(report,indent=2))
    return report


if __name__=="__main__":
    import argparse
    import sys
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("directory","out","harness"):
        p.add_argument(name,type=lambda s:Path(s).resolve())
    args=p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        model(args.directory,args.out)
