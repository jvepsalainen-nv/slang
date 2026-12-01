"""Retain every transport and shutdown error, plus sampled GPU capacity for each scored arm."""
import argparse
from collections import Counter
import gzip
import json
import math
from pathlib import Path
from statistics import median
from verify_schedule import ScheduleAudit, console_ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix",type=Path)
    parser.add_argument("out",type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    plan = json.loads((args.matrix/"matrix.json").read_text())
    rows = []
    with gzip.open(args.out/"worker-faults.jsonl.gz","wt",encoding="utf-8") as faults:
        for arm in plan["arms"]:
            key=arm["key"]
            directory=args.matrix/key
            run=json.loads((directory/"run.json").read_text())
            types=Counter()
            stops=[]
            trace=directory/"events.jsonl"
            schedule=None
            if trace.exists():
                protocol=json.loads((directory/"protocol.json").read_bytes())
                audit=ScheduleAudit(protocol["worker_ceiling"],protocol["gpu_ceiling"])
                for line in trace.open(encoding="utf-8"):
                    event=json.loads(line)
                    audit.observe(event)
                    if event["event"] == "worker_stop":
                        stops.append(event)
                    if event["event"] in ("worker_fault","shutdown_fault","output_error"):
                        types[(event["event"],event.get("fault","output freshness"))]+=1
                        faults.write(json.dumps(dict(arm=key,**event))+"\n")
                schedule=audit.finish(console_ids(directory))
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
                worker_shutdown=shutdown, schedule_audit=schedule,
                remaining_after_cleanup=run["remaining_after_cleanup"],worker_fault_counts=[
                    dict(event=e,fault=f,count=n) for (e,f),n in sorted(types.items())],
                host_memory_samples=len(host_available),
                min_host_available_GiB=min(host_available, default=None),
                max_host_available_GiB=max(host_available, default=None),
                gpu_samples=len(device),gpu_samples_at_90pct_vram=sum(r>=.9 for r in ratios),
                max_device_vram_percent=100*max(ratios) if ratios else None,
                max_device_used_GiB=max((g["vram_used_bytes"]/2**30 for _,g in device),default=None)))
    (args.out/"summary.json").write_text(json.dumps(rows,indent=2))


if __name__=="__main__":
    main()
