"""Collect paired rollout metrics, residual output evidence and the non-overlap check."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
from blocking_matrix import schedule
from classify_replay_outputs import classify
from replay_trial_review import read,save
from verify_schedule import ScheduleAudit, console_ids


def audit_resources(arm):
    protocol = read(arm / "protocol.json")
    readings = [
        sample["nvidia"][0]["gpu_busy_percent"]
        for sample in read(arm / "run.workers.json")
        if sample.get("nvidia") and sample["nvidia"][0].get("gpu_busy_percent") is not None
    ]
    result = dict(gpu_busy_samples=len(readings),
                  gpu_busy_median_percent=median(readings) if readings else None,
                  gpu_busy_peak_percent=max(readings, default=None))
    events = arm / "events.jsonl"
    if events.is_file():
        audit = ScheduleAudit(protocol["worker_ceiling"], protocol["gpu_ceiling"])
        with events.open(encoding="utf-8") as stream:
            for line in stream:
                audit.observe(json.loads(line))
        result["schedule"] = audit.finish(console_ids(arm))
    return result


def summarize(root,review):
    pairs={}
    intervals=[]
    residual=[]
    producers=read((Path(__file__).resolve().parents[1] / "slang-test-cpp" / "review")/"outputs/default-control/single-writers.json")
    for name in dict.fromkeys(k.rsplit("-",1)[0] for k,_,_,_ in schedule()):
        item=read(review/name/"pair.json")
        arms=item["arms"]
        roots=[Path(read(root/"arms"/a["arm"]/"protocol.json")["fixture"]) for a in arms]
        classifications=Counter()
        for row in read(review/name/"output-triage.json")["rows"]:
            if row["classification"]!="unresolved":
                continue
            try:
                entry=classify(row["path"],roots,producers)
            except (ValueError,AssertionError,UnicodeError,IndexError):
                entry=dict(path=row["path"],classification="unresolved",raw_sha256=row.get("raw_sha256"))
            residual.append(dict(pair=name,**entry))
            classifications[entry["classification"]]+=1
        comparisons={}
        for field in ("wall_s","peak_tree_gib","mean_cores","seconds_at_7_6_cores"):
            x,y=[a[field] for a in arms]
            comparisons[field]=dict(stock=x,prototype=y,ratio=y/x if x else None)
        for a in arms:
            r=read(root/"arms"/a["arm"]/"run.json")
            intervals.append(dict(arm=a["arm"],launch_ns=r["launch_utc_ns"],
                                  empty_ns=r["launch_utc_ns"]+round(r["verified_tree_empty_s"]*1e9)))
        resource_audits = [audit_resources(root / "arms" / a["arm"]) for a in arms]
        pairs[name]=dict(metrics=comparisons,resources=resource_audits,console=item["case_comparison"],outputs=item["output_triage"],
                         residual=classifications,program_differences=item["differing_programs"],
                         replay_sessions=item["replay_counts"],matched_recordings=item["matched_replays"])
    intervals.sort(key=lambda i:i["launch_ns"])
    gaps=[(b["launch_ns"]-a["empty_ns"])/1e9 for a,b in zip(intervals,intervals[1:])]
    assert min(gaps)>0
    save(review/"intervals.json",dict(min_gap_s=min(gaps),runs=intervals))
    with gzip.open(review/"residual-evidence.jsonl.gz","wt",encoding="utf-8") as f:
        for row in residual:
            f.write(json.dumps(row)+"\n")
    primary={}
    for suite in ("generated","default"):
        group=[pairs[f"{suite}-8-r{i}"] for i in range(1,6)]
        primary[suite]={}
        for field in ("wall_s","peak_tree_gib","mean_cores","seconds_at_7_6_cores"):
            rows=[p["metrics"][field] for p in group]
            stats={k:median(r[k] for r in rows) for k in ("stock","prototype")}
            ratios=[r["ratio"] for r in rows if r["ratio"] is not None]
            primary[suite][field]=dict(**stats,ratio_of_medians=stats["prototype"]/stats["stock"] if stats["stock"] else None,
                                       paired_ratios=ratios,median_ratio=median(ratios) if ratios else None)
    save(review/"rollout.json",dict(primary=primary,pairs=pairs))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("review",type=Path)
    a=p.parse_args()
    summarize(a.root,a.review)
