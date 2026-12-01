"""Attribute completed server calls and join the native timing to the coordinator's dispatch."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import statistics

def quantiles(values):
    if not values:return {}
    values=sorted(values)
    return dict(count=len(values),sum=sum(values),p50=statistics.median(values),p95=values[round((len(values)-1)*.95)])

def summarize(root,key):
    directory=root/key
    data={}
    for path in (root/"server-events"/key).glob("*.tsv"):
        pid=int(path.stem.split("-")[0])
        with path.open(encoding="utf-8",newline="") as stream:
            for r in csv.DictReader(stream,delimiter="\t"):
                for k,v in list(r.items()):
                    if k not in ("kind","unit"):r[k]=int(v)
                r["pid"]=pid
                data[(pid,r["id"],r["begin_unix_ns"])]=r
    if not data:raise ValueError(f"No native server measurements in {directory}")
    events=directory/"events.jsonl"
    dispatch={}
    acks={}
    if events.exists():
        with events.open(encoding="utf-8") as stream:
            for line in stream:
                e=json.loads(line)
                if e["event"] in ("dispatch","ack"):
                    (dispatch if e["event"]=="dispatch" else acks)[(e["pid"],e["request"])]=e
    stages=defaultdict(Counter)
    cold_gap,warm_gap,negative=[],[],[]
    notable=[]
    direct=0
    known_servers={pid for pid,_ in dispatch}
    peer_rows=set()
    unit_costs=defaultdict(Counter)
    for (pid,rid,_),r in data.items():
        identity=(pid,rid)
        # Native meta-tests spawn their own servers. Where coordinator events exist,
        # isolate direct RPCs by both request ID and worker PID.
        if dispatch and (identity not in dispatch and not (r["kind"]=="shutdown" and pid in known_servers)):
            continue
        if identity in dispatch:
            peer_rows.add(identity)
        totals=stages[r["kind"]]
        totals["count"]+=1
        for field,v in r.items():
            if field.endswith("_us") or field in ("encoded_bytes","session_misses","dll_misses"):totals[field]+=v
        if r["unit"]:
            unit_costs[r["unit"]]["count"]+=1
            unit_costs[r["unit"]]["service_us"]+=r["native_unit_us"]
        if identity not in acks or identity not in dispatch:continue
        d,a=dispatch[identity],acks[identity]
        direct+=1
        gap=(r["begin_unix_ns"]-d["run"])/1000-d["us"]-a["write_us"]
        if gap<0:negative.append(gap)
        (cold_gap if d["ordinal"]==1 else warm_gap).append(gap)
        if gap>40_000:
            notable.append(dict(case=d["case"],ordinal=d["ordinal"],gap_us=gap,pid=pid,request=rid))
    metric=json.loads((directory/"run.json").read_text())
    return dict(key=key,parent_s=metric["parent_wall_s"],peak_bytes=metric["peak_job_commit_bytes"],
                process_scope="direct known coordinator peers" if dispatch else "all servers including native meta-tests",
                server_processes=len({r["pid"] for r in data.values()}),direct_joined_acks=direct,
                acks_without_server_completion=len(acks.keys()-peer_rows),stages_by_tool=stages,
                launch_or_idle_to_server_us=dict(first_request=quantiles(cold_gap),reused_worker=quantiles(warm_gap),
                                                  negative_clock_or_overlap=quantiles(negative)),
                long_wake_examples=sorted(notable,key=lambda r:-r["gap_us"])[:12],
                expensive_units=sorted((dict(unit=k,**v) for k,v in unit_costs.items()),key=lambda r:-r["service_us"])[:20])

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("key")
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(summarize(args.root,args.key),indent=2))
