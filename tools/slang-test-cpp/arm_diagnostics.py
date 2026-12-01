"""Retain every transport and shutdown error, plus sampled GPU capacity for each scored arm."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path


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
            trace=directory/"events.jsonl"
            if trace.exists():
                for line in trace.open(encoding="utf-8"):
                    event=json.loads(line)
                    if event["event"] in ("worker_fault","shutdown_fault","output_error"):
                        types[(event["event"],event.get("fault","output freshness"))]+=1
                        faults.write(json.dumps(dict(arm=key,**event))+"\n")
            samples=json.loads((directory/"run.workers.json").read_text())
            device=[]
            for sample in samples:
                data=sample.get("nvidia")
                if isinstance(data,list) and data and isinstance(data[0],dict) and data[0].get("vram_total_bytes"):
                    device.append((sample["t_s"],data[0]))
            ratios=[g["vram_used_bytes"]/g["vram_total_bytes"] for _,g in device]
            rows.append(dict(arm=key,exit=run["exit_code"],natural_survivors=run["survivors"],
                remaining_after_cleanup=run["remaining_after_cleanup"],worker_fault_counts=[
                    dict(event=e,fault=f,count=n) for (e,f),n in sorted(types.items())],
                gpu_samples=len(device),gpu_samples_at_90pct_vram=sum(r>=.9 for r in ratios),
                max_device_vram_percent=100*max(ratios) if ratios else None,
                max_device_used_GiB=max((g["vram_used_bytes"]/2**30 for _,g in device),default=None)))
    (args.out/"summary.json").write_text(json.dumps(rows,indent=2))


if __name__=="__main__":
    main()
