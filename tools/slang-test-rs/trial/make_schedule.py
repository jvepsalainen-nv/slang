"""Use a completed RPC trace to order whole files for another run at the same or a new worker limit."""
import argparse
from collections import defaultdict, deque
import json
from pathlib import Path

from runtime_phases import requests


def build_order(directory, key, split_before=None):
    cases = {}
    costs = defaultdict(lambda: [0.0, 0.0])
    with (directory / (key+"-events.jsonl")).open(encoding="utf-8") as events:
        for line in events:
            row = json.loads(line)
            if row["event"] == "manifest" and row["command"] != "UNIT":
                file = row["file"]
                cases[row["case"]] = file, bool(row["required"] & (1|2|4|8|32|64))
                costs[file]
    for start, end, case in requests(directory, key):
        if case in cases:
            file, gpu = cases[case]
            costs[file][int(gpu)] += end-start

    def mix(files):
        queues = [[], []]
        for file in files:
            cpu, gpu = costs[file]
            queues[int(gpu > cpu)].append((cpu+gpu, file))
        queues = [deque(sorted(q, key=lambda x: (-x[0],x[1]))) for q in queues]
        total = [sum(cost for cost,_ in q) for q in queues]
        served = [0.0, 0.0]
        while any(queues):
            # Start expensive files early, while admitting both classes in proportion to
            # their historical work. A mixed file always stays with its own prerequisites.
            side = min((i for i in range(2) if queues[i]),
                       key=lambda i: served[i]/total[i] if total[i] else 1.0)
            cost, file = queues[side].popleft()
            served[side] += cost
            yield file

    if split_before:
        return [*mix(f for f in costs if f < split_before),
                *mix(f for f in costs if f >= split_before)]
    return list(mix(costs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("trace")
    parser.add_argument("output",type=Path)
    parser.add_argument("--split-before",help="Preserve the two lexical file cohorts on either side of this path.")
    args = parser.parse_args()
    args.output.write_text(json.dumps(build_order(args.directory,args.trace,args.split_before),indent=2))
