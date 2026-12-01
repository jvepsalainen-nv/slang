"""Compare private memory for the same native workers at their first observation and 60 s later."""
import json
from pathlib import Path
from statistics import median


def summarize(samples):
    seen={}
    lifetimes=[]
    for row in samples:
        current={}
        for process in row.get("sampled",[]):
            size=process.get("private_bytes")
            if process["name"].lower()!="test-server.exe" or size is None:
                continue
            pid=process["pid"]
            trace=seen.get(pid)
            if trace is None:
                trace=[]
                lifetimes.append(trace)
            trace.append((row["t_s"],size))
            current[pid]=trace
        seen=current
    differences=[]
    for trace in lifetimes:
        first,baseline=trace[0]
        at_minute=next((size for t,size in trace if t>=first+60),None)
        if at_minute is not None:
            differences.append((baseline,at_minute))
    mib=2**20
    return dict(observed_lifetimes=len(lifetimes),observed_at_60s=len(differences),
                median_initial_mib=median(a/mib for a,_ in differences) if differences else None,
                median_at_60s_mib=median(b/mib for _,b in differences) if differences else None,
                median_change_mib=median((b-a)/mib for a,b in differences) if differences else None,
                peak_individual_mib=max((s/mib for trace in lifetimes for _,s in trace),default=None))


def report(root):
    sources=[(f"Matched {n} workers",name,f"matched-full/1-{arm}{n}.workers.json")
             for n in (4,8,16) for arm,name in (("A","C++"),("B","Rust"))]
    sources.extend([("Earlier Rust survey, 8 permits","Persistent","local-windows-default/B.workers.json"),
                    ("Earlier Rust survey, 8 permits","Recycle at 128","parallel-full/recycle-8.workers.json")])
    rows=[]
    for workload,runner,path in sources:
        if (root/path).is_file():
            summary=summarize(json.loads((root/path).read_text()))
            rows.append(dict(workload=workload,runner=runner,source=path,**summary))
    if not rows:return False
    (root/"worker-memory.json").write_text(json.dumps(rows,indent=2))
    lines=["# How native worker memory changes during the full Windows suite","",
           "For each native test-server process, the Windows supervisor samples private bytes roughly every two seconds. The first three memory columns follow the same workers from their first sample to the first sample at least 60 seconds later. Each uninterrupted sequence for a PID counts once. The last column also includes shorter-lived workers.","",
           "| Run | Runner | Observed lifetimes | Observed for 60 s | Initial median MiB | At 60 s median MiB | Median paired change MiB | Largest individual sample MiB |",
           "|---|---|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        values=[row[k] for k in ("median_initial_mib","median_at_60s_mib","median_change_mib","peak_individual_mib")]
        cells=["—" if v is None else f"{v:,.0f}" for v in values]
        lines.append(f"| {row['workload']} | {row['runner']} | {row['observed_lifetimes']} | {row['observed_at_60s']} | "+" | ".join(cells)+" |")
    lines+=["","The 60-second columns select for workers that remain alive. Recycling changes which workers qualify. Private bytes can grow as workers load compiler components and run different tests. These measurements alone cannot identify a leak.",
            "","Whole-job peak commit includes descendants and coordinators. GPU memory is sampled separately. [Matched whole-tree peaks](matched-limits.md) · [GPU telemetry](runtime-activity.md) · [Raw sample locations](worker-memory.json)"]
    (root/"worker-memory.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return True


if __name__=="__main__":
    import sys
    report(Path(sys.argv[1]))
