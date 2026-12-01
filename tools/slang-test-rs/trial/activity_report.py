"""Describe the sampled runtime profile of the stock C++ and independent Rust runners."""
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
    profiles = [(d, row) for row in load(d/"results.json")]
    four = root/"four-workers"/"unrestricted"
    if (four/"parity.json").is_file():
        for arm in "AB":
            key = arm+"4"
            profiles.append((four, dict(key=key, arm=arm, workers=4, metric=load(four/(key+".json")))))
    for directory, row in profiles:
        key=row["key"];raw=directory/(key+".activity.json")
        if row["arm"] not in ("A","B"):continue
        if not raw.exists():continue
        profile=summarize(load(raw),row["metric"])
        if profile:
            samples=load(directory/(key+".workers.json"))
            gpu=[g for s in samples for g in s.get("nvidia",[]) if g.get("index")==0 and "gpu_busy_percent" in g]
            if gpu:
                profile["gpu"]=dict(mean_busy=sum(x["gpu_busy_percent"] for x in gpu)/len(gpu),
                    frac_at_least_90=sum(x["gpu_busy_percent"]>=90 for x in gpu)/len(gpu),
                    sampled_peak_vram_gib=max(x.get("vram_used_bytes",0) for x in gpu)/2**30,
                    minimum_host_free_gib=min(s["host_available_bytes"] for s in samples if "host_available_bytes" in s)/2**30)
            data[key]=dict(workers=row["workers"],arm=row["arm"],**profile)
    if not data:return False
    data = dict(sorted(data.items(), key=lambda item: (item[1]["workers"], item[1]["arm"])))
    (root/"runtime-activity.json").write_text(json.dumps(data,indent=2))
    lines=["# How many CPU cores and workers were active during the full suite?", "",
           "The stock C++ and independent Rust coordinators use the same pinned compiler, test-server and default Windows suite. Outer retries are disabled. Windows Job Objects account for the entire tree, including transient compiler children. The host has 24 logical CPUs. Core-equivalents are accumulated CPU seconds divided by command elapsed seconds. Six core-equivalents means 25% of this host’s CPU capacity over that interval. The [matched-limit trials](matched-limits.md) report memory peaks and per-case parity with production retries.", "",
           "| Run | Worker ceiling | Command s | Mean cores | Host CPU capacity | Native workers alive, mean | Native workers on CPU, mean / p95 / max | Native workers running or ready, mean | Native workers receiving CPU per 250 ms, mean | Observer CPU s |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for key,r in data.items():
        dist=r["distribution"];running=dist["worker_running"]
        lines.append(f"| {key} | {r['workers']} | {r['elapsed_s']:.1f} | {r['mean_cores']:.2f} | {r['capacity_percent']:.1f}% | {dist['worker_live']['mean']:.2f} | {running['mean']:.2f} / {running['p95']} / {running['peak']} | {dist['worker_ready_or_running']['mean']:.2f} | {dist['worker_cpu_active_interval']['mean']:.2f} | {r['observer_cpu_s']:.1f} |")
    lines+=["","A is stock C++ and B is the independent Rust runner. Each native worker group includes one test-server process and its descendants. On-CPU counts sample the groups with a running thread. Interval counts include groups that received at least 1 ms of CPU within roughly 250 ms. Waiting workers can hold an outstanding request. Means are weighted by elapsed time."]
    lines+=["","The raw .activity.json files contain every snapshot. The companion runtime-activity.json contains five-second time bins, sampled group counts and CPU summaries. The measurement process is outside each Job Object. Its own CPU is reported separately. [Request-level timing by backend](scaling-costs.md)"]
    if any("gpu" in r for r in data.values()):
        lines+=["","The NVIDIA samples measure the whole RTX 4090, including other host activity. GPU busy means the fraction of the interval when work ran on the GPU. It does not measure host-side driver waits or the occupancy of individual kernels.","",
                "| Run | Mean GPU busy | Samples at least 90% busy | Peak sampled VRAM GiB | Minimum free host RAM GiB |",
                "|---|---:|---:|---:|---:|"]
        for k,r in data.items():
            if "gpu" in r:
                g=r["gpu"];lines.append(f"| {k} | {g['mean_busy']:.1f}% | {100*g['frac_at_least_90']:.1f}% | {g['sampled_peak_vram_gib']:.1f} | {g['minimum_host_free_gib']:.1f} |")
    if (root/"four-workers"/"pinned"/"parity.json").is_file():
        lines+=["","[Four-worker measurements with and without a four-core processor affinity limit](four-workers/comparison.md)"]
    if (root/"runtime-phases.md").is_file():
        lines+=["","[CPU usage and the tests active at each phase](runtime-phases.md)"]
    if (root/"cpp-rust-runtime.png").exists():
        lines+=["","![Process-tree CPU and concurrent workers over elapsed time](cpp-rust-runtime.png)"]

    (root/"runtime-activity.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return True


if __name__=="__main__":
    import sys
    render(Path(sys.argv[1]))
