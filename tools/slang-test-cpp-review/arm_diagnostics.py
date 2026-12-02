"""Retain every transport and shutdown error, plus sampled GPU capacity for each scored arm."""
import argparse
from collections import Counter
import gzip
import json
import math
from pathlib import Path
import re
from statistics import median
from verify_schedule import ScheduleAudit, console_ids


STOCK_REPLAY = re.compile(r"\[([^\[\]\r\n]+)\] (?:retrying once on a freshly spawned test server|"
                          r"no test server could be spawned; retrying once)")


def stock_replay_announcements(directory, output):
    count = 0
    with (directory / "run.log").open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            for match in STOCK_REPLAY.finditer(line):
                count += 1
                output.write(json.dumps(dict(arm=directory.name, event="stock_replay_announcement",
                                             case=match[1], console=line.rstrip())) + "\n")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--arm", action="append", help="limit the report to this matrix arm")
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    plan = json.loads((args.matrix/"matrix.json").read_text())
    selected = set(args.arm or [arm["key"] for arm in plan["arms"]])
    unknown = selected - {arm["key"] for arm in plan["arms"]}
    if unknown:
        parser.error(f"unknown matrix arms: {sorted(unknown)}")
    rows = []
    with gzip.open(args.out/"worker-faults.jsonl.gz","wt",encoding="utf-8") as faults:
        for arm in plan["arms"]:
            key=arm["key"]
            if key not in selected:
                continue
            directory=args.matrix/key
            run=json.loads((directory/"run.json").read_text())
            types=Counter()
            stops=[]
            trace=directory/"events.jsonl"
            schedule=None
            recovery = dict(source="unavailable", generations_serving_requests=None, worker_start_events=None,
                            transport_replay_dispatches=None, stock_replay_announcements=None)
            if trace.exists():
                protocol=json.loads((directory/"protocol.json").read_bytes())
                audit=ScheduleAudit(protocol["worker_ceiling"],protocol["gpu_ceiling"])
                serving = set()
                replays = 0
                for line in trace.open(encoding="utf-8"):
                    event=json.loads(line)
                    audit.observe(event)
                    if event["event"] == "dispatch":
                        serving.add(event["generation"])
                        replays += int(event["replay"] > 0)
                    if event["event"] == "worker_stop":
                        stops.append(event)
                    if event["event"] in ("worker_fault","shutdown_fault","output_error"):
                        types[(event["event"],event.get("fault","output freshness"))]+=1
                        faults.write(json.dumps(dict(arm=key,**event))+"\n")
                schedule=audit.finish(console_ids(directory))
                recovery.update(source="C++ events", generations_serving_requests=len(serving),
                                transport_replay_dispatches=replays)
            elif arm["name"] == "rust":
                starts = replays = 0
                with (directory / "rust-events.jsonl").open(encoding="utf-8") as events:
                    for event in map(json.loads, events):
                        kind = event["event"]
                        if kind == "worker_start":
                            starts += 1
                        elif kind == "dispatch" and event["transport"] > 1:
                            replays += 1
                        elif kind == "transport_failure" or kind == "rpc" and event.get("error"):
                            types[(kind, "spawn failure" if kind == "transport_failure" else "RPC error")] += 1
                            faults.write(json.dumps(dict(arm=key, **event)) + "\n")
                recovery.update(source="Rust events", worker_start_events=starts, transport_replay_dispatches=replays)
            elif arm["name"] == "stock":
                recovery.update(source="stock console",
                                stock_replay_announcements=stock_replay_announcements(directory, faults))
            samples=json.loads((directory/"run.workers.json").read_text())
            host_available = [s["host_available_bytes"] / 2**30 for s in samples if "host_available_bytes" in s]
            device=[]
            for sample in samples:
                data=sample.get("nvidia")
                if isinstance(data,list) and data and isinstance(data[0],dict) and data[0].get("vram_total_bytes"):
                    device.append((sample["t_s"],data[0]))
            ratios=[g["vram_used_bytes"]/g["vram_total_bytes"] for _,g in device]
            elapsed=sorted(r["shutdown_elapsed_us"]/1e6 for r in stops if "shutdown_elapsed_us" in r)
            deadlines=[r["exited_before_deadline"] for r in stops if "exited_before_deadline" in r]
            byte_counts=[r["stdout_bytes"] for r in stops if "stdout_bytes" in r]
            shutdown = dict(
                retirements=len(stops),
                measured_retirements=len(elapsed),
                exceeded_deadline=deadlines.count(False) if len(deadlines) == len(stops) else None,
                above_two_seconds=sum(t > 2 for t in elapsed) if len(elapsed) == len(stops) else None,
                median_s=median(elapsed) if elapsed else None,
                p95_nearest_rank_s=elapsed[math.ceil(.95*len(elapsed))-1] if elapsed else None,
                max_s=max(elapsed, default=None),
                stdout_bytes=sum(byte_counts) if len(byte_counts) == len(stops) else None,
            ) if trace.exists() else None
            rows.append(dict(arm=key,exit=run["exit_code"],natural_survivors=run["survivors"],
                worker_shutdown=shutdown, schedule_audit=schedule, worker_recovery=recovery,
                remaining_after_cleanup=run["remaining_after_cleanup"],worker_fault_counts=[
                    dict(event=e,fault=f,count=n) for (e,f),n in sorted(types.items())],
                host_memory_samples=len(host_available),
                min_host_available_GiB=min(host_available, default=None),
                max_host_available_GiB=max(host_available, default=None),
                gpu_samples=len(device),gpu_samples_at_90pct_vram=sum(r>=.9 for r in ratios),
                max_device_vram_percent=100*max(ratios) if ratios else None,
                max_device_used_GiB=max((g["vram_used_bytes"]/2**30 for _,g in device),default=None)))
    (args.out/"summary.json").write_text(json.dumps(rows,indent=2))
    lines = ["# Worker recovery across the measured runs", "",
             "A transport replay dispatch sends a request on the second transport attempt. The first attempt "
             "can fail during startup before sending anything. Outer test retries "
             "and ordinary worker replacements at phase boundaries use separate accounting. Stock prints "
             "an announcement before attempting a fresh connection. Its console cannot confirm that a "
             "second request was sent. A dash means the source does not expose the measurement.", "",
             "| Run | Evidence | C++ worker generations that dispatched | Rust worker starts | "
             "Transport replay dispatches | Stock replay announcements | Processes after cleanup |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for row in rows:
        rec = row["worker_recovery"]
        counts = [rec[name] for name in ("generations_serving_requests", "worker_start_events",
                                         "transport_replay_dispatches", "stock_replay_announcements")]
        cells = " | ".join("—" if count is None else str(count) for count in counts)
        lines.append(f"| {row['arm']} | {rec['source']} | {cells} | {row['remaining_after_cleanup']} |")
    lines += ["", "[Fault events and stock console excerpts](worker-faults.jsonl.gz) · "
              "[Worker retirement, reservation and cleanup records](summary.json)"]
    (args.out/"README.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__=="__main__":
    main()
