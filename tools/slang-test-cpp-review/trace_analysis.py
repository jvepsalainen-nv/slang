"""Attribute worker-slot occupancy and eligible queue waits on a completed candidate timeline."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import re
import sys


def trace_rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def quantiles(values):
    if not values:
        return {}
    values = sorted(values)
    return {f"p{pct}": values[round((len(values)-1)*pct/100)] for pct in (50, 95, 99, 100)}


def inspect_window(directory, start, end):
    """Attribute a wall-clock interval to native cases, group occupancy and new arrivals."""
    run = json.loads((directory / "run.json").read_bytes())
    if not 0 <= start < end <= run["parent_wall_s"]:
        raise ValueError("Window must lie within the coordinator's lifetime")
    origin = None
    active, calls = {}, {}
    queue, depth = 0, Counter()
    native, group_time, event_counts = Counter(), Counter(), Counter()
    arrivals = []
    previous = 0
    for event in trace_rows(directory/"events.jsonl"):
        if origin is None:
            origin = (event["run"] - run["launch_utc_ns"]) / 1e9
        t = origin + event["us"] / 1e6
        width = max(0, min(t, end) - max(previous, start))
        if width:
            depth[queue] += width
            for case in calls.values():
                native[case] += width
            for group in active.values():
                group_time[group] += width
        if t >= end:
            break
        previous = t
        kind = event["event"]
        if start <= t:
            event_counts[kind] += 1
        if kind == "queued":
            queue = event["queued"]
            if start <= t:
                arrivals.append(t)
        elif kind == "admitted":
            queue = event["queued"]
            active[event["slot"]] = event["group"]
        elif kind == "group_done":
            del active[event["slot"]]
        elif kind == "dispatch":
            calls[event["request"]] = event["case"]
        elif kind in ("ack", "worker_fault", "output_error"):
            calls.pop(event["request"], None)
    if abs(sum(depth.values()) - (end-start)) > 1e-5:
        raise ValueError("Trace does not span the requested window")
    boundaries = [start, *arrivals, end]
    return dict(arm=directory.name, start_s=start, end_s=end, event_counts=event_counts,
                queue_depth_seconds=depth, total_native_slot_s=sum(native.values()),
                total_group_slot_s=sum(group_time.values()), native_cases=dict(native.most_common()),
                admitted_groups=dict(group_time.most_common()),
                longest_gap_between_arrivals_in_window_s=max(b-a for a,b in zip(boundaries,boundaries[1:])))


def charge(windows, start_s, end_s, rates):
    while start_s < end_s:
        index = int(start_s // 5)
        stop = min(end_s, (index + 1) * 5)
        for key, rate in rates.items():
            windows[index][key] += (stop-start_s) * rate
        start_s = stop


def analyze(directory, out):
    run, protocol = [json.loads((directory / file).read_text()) for file in ("run.json", "protocol.json")]
    slots, permits = protocol["worker_ceiling"], protocol["gpu_ceiling"]
    events = directory / "events.jsonl"
    groups, owners = {}, defaultdict(list)
    for e in trace_rows(events):
        if e["event"] == "manifest":
            groups[e["group"]] = e["device_group"]
        elif e["event"] == "admitted":
            owners[e["group"]] = e["reservations"]
    hold, queue, running, in_flight = set(), {}, {}, {}
    total_wire, faults, load, backend = Counter(), Counter(), Counter(), defaultdict(Counter)
    waits, windows = {}, defaultdict(Counter)
    samples = defaultdict(list)
    by_group = defaultdict(Counter)
    device_count = 0
    prev = 0
    first_ack = last_queued = None
    discovered, modules = [], []
    origin = None
    # Charge queue state only at group-state transitions. A group can wait on several
    # conditions. Attribute ownership first, then a device permit, then a full slot pool.
    previous_group_us = 0
    for e in trace_rows(events):
        kind, t = e["event"], e["us"]
        if origin is None:
            origin = (e["run"] - run["launch_utc_ns"]) / 1e9
        if t < prev:
            raise ValueError("nonmonotonic trace")
        interval = t-prev
        load[len(in_flight)] += interval
        if interval:
            charge(windows, origin + prev/1e6, origin + t/1e6,
                   dict(native_rpc_slot_s=len(in_flight), all_slots_in_rpc_s=int(len(in_flight)==slots)))
        prev = t
        group = e.get("group")
        if kind in ("queued", "admitted", "group_done"):
            delta = (t-previous_group_us)/1e6
            ready_cpu = ready_device = 0
            for waiting in queue:
                if hold.intersection(owners[waiting]):
                    reason = "artifact_owned"
                elif groups[waiting] and device_count >= permits:
                    reason = "device_permits_exhausted"
                elif len(running) >= slots:
                    reason = "pool_full"
                else:
                    reason = "eligible_slot_available"
                waits[waiting][reason] += delta
                if reason in ("pool_full", "eligible_slot_available"):
                    if groups[waiting]:
                        ready_device += 1
                    else:
                        ready_cpu += 1
            charge(windows, origin + previous_group_us/1e6, origin + t/1e6,
                   dict(eligible_cpu_group_s=ready_cpu, eligible_device_group_s=ready_device,
                        eligible_cpu_while_pool_full_s=int(bool(ready_cpu) and len(running)==slots),
                        eligible_cpu_while_slot_free_s=int(bool(ready_cpu) and len(running)<slots),
                        queue_empty_s=int(not queue)))
            previous_group_us = t
            if kind == "queued":
                last_queued = t
                queue[group] = t
                waits[group] = Counter()
            elif kind == "admitted":
                queued_at = queue.pop(group)
                by_group[group].update(waits.pop(group))
                samples["queue_age_s"].append((t-queued_at)/1e6)
                running[group] = t
                hold.update(owners[group])
                device_count += groups[group]
            else:
                start = running.pop(group)
                by_group[group]["service_s"] += (t-start)/1e6
                hold.difference_update(owners[group])
                device_count -= groups[group]
        elif kind == "discovery_complete":
            discovered.append(origin + t/1e6)
        elif kind == "dispatch":
            in_flight[e["request"]] = t
        elif kind in ("ack", "worker_fault", "output_error"):
            start = in_flight.pop(e["request"], None)
            if kind == "worker_fault":
                faults[e["fault"]] += 1
            if start is not None:
                suffix = re.search(r" \(([^()]+)\)$", e["case"])
                key = "unit" if e["method"] == "unitTest" else suffix[1] if suffix else "unsuffixed tool"
                backend[key]["request_count"] += 1
                backend[key]["slot_s"] += (t-start)/1e6
            if kind == "ack":
                if first_ack is None:
                    first_ack = origin + t/1e6
                total_wire["acks"] += 1
                for field in ("write_bytes", "read_bytes", "write_us", "read_after_first_byte_us",
                              "first_byte_after_write_us", "decode_us"):
                    if field in e:
                        total_wire[field] += e[field]
                        samples[field].append(e[field])
        elif kind in ("module_produced", "module_input_verified"):
            modules.append(e)
    assert not (queue or running or in_flight), (queue, running, in_flight)
    out.mkdir(parents=True, exist_ok=True)
    total_waits = Counter()
    with gzip.open(out / "group-waits.jsonl.gz", "wt", encoding="utf-8") as stream:
        for group, charges in sorted(by_group.items()):
            total_waits.update(charges)
            stream.write(json.dumps(dict(group=group, seconds=charges, resources=owners[group])) + "\n")
    (out / "module-provenance.json").write_text(json.dumps(modules, indent=2))
    from profile_run import cpu_bins
    for b in cpu_bins(json.loads((directory / "run.activity.json").read_text()),run):
        w = windows[int(b["t"]//5)]
        w["observed_s"] = b["seconds"]
        w["mean_cores"] = b["cores"]
        w["mean_worker_groups_receiving_cpu"] = b["worker_cpu_active_interval"]
    for row in json.loads((directory / "run.workers.json").read_text()):
        gpus = row.get("nvidia") or []
        if isinstance(gpus,list) and gpus and isinstance(gpus[0],dict) and isinstance(gpus[0].get("gpu_busy_percent"),(float,int)):
            w = windows[int(row["t_s"]//5)]
            w["gpu_busy_sample_sum_percent"] += gpus[0]["gpu_busy_percent"]
            w["gpu_samples"] += 1
    for w in windows.values():
        if w["gpu_samples"]:
            w["mean_gpu_busy_sample_percent"] = w.pop("gpu_busy_sample_sum_percent")/w["gpu_samples"]
    report = dict(arm=directory.name, first_ack_from_launch_s=first_ack,
                  discovery_complete_from_launch_s=discovered,
                  drain_after_last_queued_s=run["parent_wall_s"]-origin-last_queued/1e6 if last_queued else None,
                  wire_totals=total_wire, distributions={k:quantiles(v) for k,v in samples.items()},
                  native_rpc_concurrency_s={k:v/1e6 for k,v in load.items()},
                  native_request_by_case_backend_label=backend, five_second_windows=windows,
                  group_wait_seconds=total_waits, worker_faults=faults)
    (out / "summary.json").write_text(json.dumps(report, indent=2))
    print(directory.name, report["wire_totals"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "out", "harness"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--window", type=float, nargs=2, metavar=("START", "END"),
                   help="write one interval of case-level occupancy to the output JSON file")
    args = p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        if args.window:
            report = inspect_window(args.directory, *args.window)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, indent=2))
        else:
            analyze(args.directory, args.out)
