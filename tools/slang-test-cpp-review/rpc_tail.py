"""Measure the end of one worker request after all overlapping requests have finished."""
import argparse
import json
from pathlib import Path
import sys

from replay_trial_review import read, save


def inspect(arm, case):
    run = read(arm / "run.json")
    outstanding = {}
    intervals = []
    with (arm / "events.jsonl").open(encoding="utf-8") as events:
        for record in map(json.loads, events):
            event = record["event"]
            if event == "start":
                epoch = record["run"]
            elif event == "dispatch":
                key = record["request"]
                if key in outstanding or record["run"] != epoch:
                    raise ValueError(f"Unmatched dispatch at {arm}: {key}")
                outstanding[key] = record
            elif event in ("ack", "worker_fault"):
                start = outstanding.pop(record["request"], None)
                if start is None:
                    if event == "worker_fault" and record["stage"] == "spawn":
                        continue
                    raise ValueError(f"Missing dispatch at {arm}: {record['request']}")
                if any(start[k] != record[k] for k in ("slot", "pid", "generation", "case", "run")):
                    raise ValueError(f"Changed request identity at {arm}")
                intervals.append((start, record))
    if outstanding:
        raise ValueError(f"Incomplete requests at {arm}")

    offset = (epoch - run["launch_utc_ns"]) / 1e9
    activity = read(arm / "run.activity.json")
    results = []
    for start, finish in intervals:
        if start["case"] != case:
            continue
        begin, end = start["us"], finish["us"]
        last_overlap = max((min(b["us"], end) for a, b in intervals
            if a["request"] != start["request"] and a["us"] < end and b["us"] > begin), default=begin)
        first_s, last_s = last_overlap / 1e6 + offset, end / 1e6 + offset
        # Use cumulative CPU between complete samples inside the interval. Report coverage.
        samples = [s for s in activity if first_s <= s["t_s"] <= last_s]
        seconds = samples[-1]["t_s"] - samples[0]["t_s"] if len(samples) >= 2 else 0
        cpu = samples[-1]["tree_cpu_s"] - samples[0]["tree_cpu_s"] if seconds else None
        results.append(dict(request=start["request"], attempt=start["attempt"], replay=start["replay"],
            pid=start["pid"], outcome=finish["event"], fault=finish.get("fault"),
            worker_exit=finish.get("exit"), read_bytes=finish.get("read_bytes"),
            dispatch_s=begin / 1e6, finished_s=end / 1e6, duration_s=(end-begin)/1e6,
            sole_outstanding_final_s=(end-last_overlap)/1e6, sample_count=len(samples),
            sampled_interval_s=seconds, sampled_tree_cpu_s=cpu, mean_cores=cpu/seconds if seconds else None))
    if not results:
        raise ValueError(f"No dispatch of {case} at {arm}")
    return dict(arm=arm.name, case=case, process_tree_wall_s=run["parent_wall_s"],
                aligned_clock_offset_s=offset, completed_requests=len(intervals), requests=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("arms", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--harness", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0,str(args.harness.resolve()))
    from host_lock import local_experiment
    with local_experiment():
        evidence = [inspect(arm, args.case) for arm in args.arms]
        save(args.out, evidence)
        for row in evidence:
            print(row["arm"], row["requests"], flush=True)
