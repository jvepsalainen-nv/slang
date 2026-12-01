"""Attribute elapsed time using flushed worker RPC records and 100 ms file-offset samples."""
from bisect import bisect_left
from collections import Counter, defaultdict
import heapq
import json
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def profile(directory,key,workload=None):
    metric=read(directory/f"{key}.json")
    offsets=read(directory/f"{key}.offsets.json")
    limits=[n for n,_ in offsets]
    manifest={};active={};elapsed=Counter();calls=Counter();buckets=Counter()
    phase_bounds={};cost=0;last=0;first=None;final=0
    file_slot=Counter();tool_slot=Counter();service=Counter();starts=Counter()
    completed_attempts=Counter()
    phase_groups=defaultdict(Counter)
    with (directory/f"{key}-events.jsonl").open("rb") as stream:
        for raw in stream:
            cost+=len(raw);e=json.loads(raw);kind=e["event"]
            if kind=="manifest":
                manifest[e["case"]]=e;continue
            if kind=="attempt":
                completed_attempts[e["case"]]=e["attempt"]
            if kind not in ("rpc","dispatch"):continue
            t=offsets[min(len(offsets)-1,bisect_left(limits,cost))][1]
            dt=t-last;last=t
            buckets[len(active)]+=dt
            mid=(e["pid"],e["ordinal"])
            if kind=="dispatch":
                c=manifest[e["case"]]
                phase="units" if c["command"]=="UNIT" else "files"
                tool=e["params"].get("toolName",e["method"])
                route=c["target"] or ",".join(k for k,bit in
                    (("vk",1),("dx12",2),("dx11",4),("metal",8),("cpu",16),("cuda",32),("wgpu",64),("llvm",128))
                    if c["required"]&bit) or "none"
                label=tool+"/"+route
                parts=e["case"].split("/")
                family=parts[1] if phase=="files" else phase
                round_name=phase+(" retries" if completed_attempts[e["case"]] else " initial")
                phase_groups[round_name].setdefault(c["file"],0.0)
                active[mid]=(t,phase,label,family,round_name,c["file"])
                phase_bounds.setdefault(phase,[t,t])
                starts["first" if e["ordinal"]==1 else "warm"]+=1
                if first is None:first=t
            else:
                start,phase,label,family,round_name,group=active.pop(mid);span=t-start
                phase_groups[round_name][group]+=span
                phase_bounds[phase][1]=t
                elapsed[phase]+=span;calls[label]+=1;tool_slot[label]+=span;file_slot[family]+=span
                service["first" if e["ordinal"]==1 else "warm"]+=span
                final=t
    samples=read(directory/f"{key}.workers.json")
    g=[x for r in samples for x in r.get("nvidia",[]) if x.get("index")==0 and "gpu_busy_percent" in x]
    host=[r["host_available_bytes"] for r in samples if "host_available_bytes" in r]
    wall=metric["parent_wall_s"]
    span=sum(elapsed.values())
    result=dict(parent_s=wall,tree_cpu_s=metric["tree_user_cpu_s"]+metric["tree_kernel_cpu_s"],
                parent_cpu_s=metric["parent_cpu_s"],slot_s=span,mean_outstanding=span/wall,
                mean_service_ms=1000*span/sum(calls.values()),rpc_count=sum(calls.values()),
                phase_span_s={k:b-a for k,(a,b) in phase_bounds.items()},phase_slot_s=elapsed,
                first_visible_ledger_write_s=offsets[0][1],before_first_dispatch_s=first,after_last_completion_s=max(0,wall-final),
                first_and_warm_count=starts,first_and_warm_slot_s=service,slot_s_by_family=file_slot,
                rpc_by_route=calls,slot_s_by_route=tool_slot,seconds_by_outstanding=buckets)
    if g:
        result.update(gpu_samples=len(g),gpu_busy_mean=sum(x["gpu_busy_percent"] for x in g)/len(g),
                      gpu_busy_median=median(x["gpu_busy_percent"] for x in g),
                      gpu_busy_above_90=sum(x["gpu_busy_percent"]>=90 for x in g)/len(g),
                      sampled_peak_vram_gib=max(x.get("vram_used_bytes",0) for x in g)/2**30)
    if host:result["minimum_host_free_gib"]=min(host)/2**30
    if workload is not None:
        workload.update(phase_groups)
    result["phase_work"]={}
    for phase,groups in phase_groups.items():
        name,longest=max(groups.items(),key=lambda entry:entry[1])
        result["phase_work"][phase]=dict(worker_seconds=sum(groups.values()),groups=len(groups),
            longest_group=name,longest_group_s=longest)
    result["ideal_schedules"]={}
    for slots in (4,8,16,24):
        lower=packed=0
        for groups in phase_groups.values():
            costs=sorted(groups.values(),reverse=True)
            lower+=max(sum(costs)/slots,costs[0])
            finishes=[0.0]*slots
            for duration in costs:
                heapq.heapreplace(finishes,finishes[0]+duration)
            packed+=max(finishes)
        result["ideal_schedules"][slots]=dict(lower_rpc_s=lower,packed_rpc_s=packed)
    return result


def render(root):
    data={}
    for folder,keys in (("matched-full",["1-B8","1-B16"]),("matched-docs",["1-B8","1-B16"]),
                        ("ellie-full",["B8","B16"]),("matched-compiler-tree",["1-B8","1-B16","2-B8","2-B16"])):
        directory=root/folder
        rows={}
        for key in keys:
            if (directory/f"{key}.offsets.json").exists() and (directory/f"{key}.json").exists():
                rows[key]=profile(directory,key)
        if rows:data[folder]=rows
    if not data:return
    (root/"scaling-costs.json").write_text(json.dumps(data,indent=2))
    lines=["# What limits scaling from eight to sixteen workers?", "",
           "The table uses Rust worker dispatch and completion records. Mean outstanding requests is the sum of all request durations divided by wall time. It includes a request while its native worker is compiling, executing, waiting on a driver or doing I/O. Mean request service time measures that whole interval. File-offset sampling has about 100 ms resolution per observation, so interpret aggregate intervals. The host GPU counter samples the RTX 4090 every two seconds across all processes.", "",
           "| Scope | Arm | Parent s | RPCs | Mean outstanding | Mean service ms | Tree CPU cores, average | Coordinator CPU s | GPU busy mean | Peak sampled VRAM GiB | Minimum free host RAM GiB |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for folder,rr in data.items():
        for key,r in rr.items():
            gpu=f"{r['gpu_busy_mean']:.0f}%" if "gpu_busy_mean" in r else "—"
            vr=f"{r['sampled_peak_vram_gib']:.1f}" if "sampled_peak_vram_gib" in r else "—"
            free=f"{r['minimum_host_free_gib']:.1f}" if "minimum_host_free_gib" in r else "—"
            lines.append(f"| {folder} | {key} | {r['parent_s']:.2f} | {r['rpc_count']} | {r['mean_outstanding']:.2f} | {r['mean_service_ms']:.1f} | {r['tree_cpu_s']/r['parent_s']:.2f} | {r['parent_cpu_s']:.2f} | {gpu} | {vr} | {free} |")
    for folder,rr in data.items():
        k8=next((k for k in rr if k.endswith("B8")),None);k16=next((k for k in rr if k.endswith("B16")),None)
        if not k8 or not k16:continue
        a,b=rr[k8],rr[k16]
        lines+=["","## "+folder,"",f"At 8 versus 16 workers the file phase spanned {a['phase_span_s'].get('files',0):.2f} versus {b['phase_span_s'].get('files',0):.2f} seconds. The unit phase spanned {a['phase_span_s'].get('units',0):.2f} versus {b['phase_span_s'].get('units',0):.2f} seconds. First dispatch occurred at {a['before_first_dispatch_s']:.2f} versus {b['before_first_dispatch_s']:.2f} seconds. The first visible manifest data appeared at {a['first_visible_ledger_write_s']:.2f} versus {b['first_visible_ledger_write_s']:.2f} seconds. This interval includes process launch, sequential discovery and unit enumeration, manifest serialization, probing and the observer's startup offset.",
                "", "| Native request / route | RPCs 8 / 16 | In-flight worker-seconds 8 / 16 | Mean service ms 8 / 16 |",
                "|---|---:|---:|---:|"]
        names=set(a["slot_s_by_route"])|set(b["slot_s_by_route"])
        for name in sorted(names,key=lambda n:b["slot_s_by_route"].get(n,0)-a["slot_s_by_route"].get(n,0),reverse=True)[:8]:
            n1=a["rpc_by_route"].get(name,0);n2=b["rpc_by_route"].get(name,0)
            s1=a["slot_s_by_route"].get(name,0);s2=b["slot_s_by_route"].get(name,0)
            lines.append(f"| {name} | {n1} / {n2} | {s1:.1f} / {s2:.1f} | {s1*1000/max(n1,1):.1f} / {s2*1000/max(n2,1):.1f} |")
    lines+=["","Request durations overlap across workers. Worker-seconds measure occupancy and should not be added to wall time. These observations can identify which calls become slower and whether workers issue concurrent work. Additional component tracing would be needed to separate compiler locks, GPU queues, driver synchronization, memory bandwidth or filesystem waits within a native call. The full-suite normal-retry and disabled-retry series are independent.",
            "","[Matching worker limits and per-case parity](matched-limits.md)"]
    (root/"scaling-costs.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    import sys
    render(Path(sys.argv[1]))
