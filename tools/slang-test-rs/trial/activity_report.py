"""Describe the sampled runtime profile of stock C++, independent Rust, and Ellie's STI."""
from collections import defaultdict
import json
from pathlib import Path


def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


FIELDS=("worker_live","worker_running","worker_ready_or_running","worker_cpu_active_interval",
        "job_live","job_running","job_ready_or_running","job_cpu_active_interval","tree_running_threads")


def summarize(rows,metric):
    total=metric["parent_wall_s"];cores=metric["logical_cpus"]
    last_t=last_cpu=0
    sums=defaultdict(float); bins=defaultdict(lambda:defaultdict(float))
    for row in rows:
        t=row["t_s"];dt=t-last_t
        if dt<=0:continue
        cpu=(row["tree_cpu_s"]-last_cpu)/dt
        vals={k:row[k] for k in FIELDS};vals["cores"]=cpu
        for field,v in vals.items():sums[field]+=v*dt
        a=last_t
        while a<t:
            idx=int(a//5)
            b=min(t,(idx+1)*5)
            for field,v in vals.items():bins[idx][field]+=v*(b-a)
            bins[idx]["span"]+=b-a
            a=b
        last_t=t;last_cpu=row["tree_cpu_s"]
    if not last_t:return None
    distribution={}
    for name in FIELDS:
        vs=sorted(r[name] for r in rows)
        distribution[name]=dict(mean=sums[name]/last_t,p95=vs[int(.95*(len(vs)-1))],peak=max(vs))
    cpu_total=metric["tree_user_cpu_s"]+metric["tree_kernel_cpu_s"]
    return dict(cpu_total_s=cpu_total,parent_cpu_s=metric["parent_cpu_s"],elapsed_s=total,logical_cpus=cores,
        mean_cores=cpu_total/total,capacity_percent=100*cpu_total/total/cores,
        observer_cpu_s=metric["observer_cpu_s"],samples=len(rows),observed_s=last_t,
        distribution=distribution,bins=[dict(t=(i*5+b["span"]/2),**{k:v/b["span"] for k,v in b.items() if k!="span"}) for i,b in sorted(bins.items())])


def render(root):
    d=root/"ellie-full"
    if not (d/"results.json").exists():return False
    data={}
    for row in load(d/"results.json"):
        key=row["key"];raw=d/(key+".activity.json")
        if key=="S8-cold" and (d/"S8-cold.stop-request.json").exists():continue
        if not raw.exists():continue
        profile=summarize(load(raw),row["metric"])
        if profile:
            samples=load(d/(key+".workers.json"))
            gpu=[g for s in samples for g in s.get("nvidia",[]) if g.get("index")==0 and "gpu_busy_percent" in g]
            if gpu:
                profile["gpu"]=dict(mean_busy=sum(x["gpu_busy_percent"] for x in gpu)/len(gpu),
                    frac_at_least_90=sum(x["gpu_busy_percent"]>=90 for x in gpu)/len(gpu),
                    sampled_peak_vram_gib=max(x.get("vram_used_bytes",0) for x in gpu)/2**30,
                    minimum_host_free_gib=min(s["host_available_bytes"] for s in samples if "host_available_bytes" in s)/2**30)
            data[key]=dict(workers=row["workers"],arm=row["arm"],**profile)
    if not data:return False
    (root/"runtime-activity.json").write_text(json.dumps(data,indent=2))
    lines=["# How many CPU cores and workers were active during the full suite?", "",
           "The stock C++ coordinator, independent Rust coordinator and Slang Test Interceptor use the same pinned compiler, test-server and default Windows suite. Outer retries are disabled. Windows Job Objects account for the entire tree, including transient compiler children. The host has 24 logical CPUs. Core-equivalents are accumulated CPU seconds divided by command elapsed seconds. Six core-equivalents means 25% of this host’s CPU capacity over that interval. Peak commit and per-case parity are in [the three-way result comparison](ellie-comparison.md).", "",
           "| Run | Worker ceiling | Command s | Mean cores | Host CPU capacity | Native workers alive, mean | Native workers on CPU, mean / p95 / max | Native workers running or ready, mean | Native workers receiving CPU per 250 ms, mean | Observer CPU s |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for key,r in data.items():
        dist=r["distribution"];running=dist["worker_running"]
        lines.append(f"| {key} | {r['workers']} | {r['elapsed_s']:.1f} | {r['mean_cores']:.2f} | {r['capacity_percent']:.1f}% | {dist['worker_live']['mean']:.2f} | {running['mean']:.2f} / {running['p95']} / {running['peak']} | {dist['worker_ready_or_running']['mean']:.2f} | {dist['worker_cpu_active_interval']['mean']:.2f} | {r['observer_cpu_s']:.1f} |")
    lines+=["","A is stock C++, B is independent Rust, and S is STI. Cold and warm refer to STI’s timing history. All timed runs start new processes. One native worker group consists of its top-level test-server process and descendants. Nested test tools count once. The Windows scheduler snapshot distinguishes groups with at least one thread running, groups with runnable threads, and groups that accumulated at least 1 ms CPU during a roughly 250 ms interval. Groups waiting on a device can remain alive and hold an outstanding request while receiving zero CPU. Ready and running snapshots are estimates at sampling instants. Averages weight each observation by elapsed time.",
           "","STI launches a C++ coordinator for each active batch. Its batch-level groups include those coordinators as well as native workers. The following table compares that logical group boundary and the common native-worker boundary. The primary table above uses the common boundary for all arms.","",
           "| Run | Live job groups, mean | Job groups actually on CPU, mean | Groups runnable or on CPU, mean | Groups with CPU during interval, mean |",
           "|---|---:|---:|---:|---:|"]
    for key,r in data.items():
        v=r["distribution"];lines.append(f"| {key} | {v['job_live']['mean']:.2f} | {v['job_running']['mean']:.2f} | {v['job_ready_or_running']['mean']:.2f} | {v['job_cpu_active_interval']['mean']:.2f} |")
    lines+=["","The raw .activity.json files contain every snapshot. The companion runtime-activity.json contains five-second time bins, sampled group counts and CPU summaries. The measurement process is outside each Job Object. Its own CPU is reported separately. [Request-level timing by backend](scaling-costs.md)"]
    if any("gpu" in r for r in data.values()):
        lines+=["","The NVIDIA samples measure the whole RTX 4090, including other host activity. GPU busy means the fraction of the interval when work ran on the GPU. It does not measure host-side driver waits or the occupancy of individual kernels.","",
                "| Run | Mean GPU busy | Samples at least 90% busy | Peak sampled VRAM GiB | Minimum free host RAM GiB |",
                "|---|---:|---:|---:|---:|"]
        for k,r in data.items():
            if "gpu" in r:
                g=r["gpu"];lines.append(f"| {k} | {g['mean_busy']:.1f}% | {100*g['frac_at_least_90']:.1f}% | {g['sampled_peak_vram_gib']:.1f} | {g['minimum_host_free_gib']:.1f} |")
    if (d/"intervention.json").exists():
        lines+=["","S16-cold includes an observed nonterminating requeue tail prior to supervisor intervention. Filtered STI runs use the published binary and exclude only the confirmed non-test diagnostic line. S8-cold was withdrawn and is omitted."]
    if (root/"runtime-activity.png").exists():
        lines+=["","![Process-tree CPU and concurrent workers over elapsed time](runtime-activity.png)"]
        if (root/"runtime-activity-relative.png").exists():lines+=["","[The same observations aligned by percent of each run's elapsed time](runtime-activity-relative.png)."]
    (root/"runtime-activity.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return True


if __name__=="__main__":
    import sys
    render(Path(sys.argv[1]))
