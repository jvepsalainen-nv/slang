"""Update the runtime comparison while each of the three coordinators is running."""
from datetime import datetime
import json
from pathlib import Path


def render(root):
    d=root/"ellie-full"
    files=list(d.glob("*.activity-live.jsonl"))
    if not files:return
    lines=["# Full-suite CPU and parallel activity", "",
           "Last sampled "+datetime.now().astimezone().isoformat(timespec="seconds")+". The table updates during the sequential trial. Each row shows the last complete two-second sample for that invocation. The CPU mean uses the whole command to that point. Worker groups on CPU come from four Windows scheduler snapshots per second. A is stock C++, B is independent Rust and S is Ellie’s STI.","",
           "| Run | State | Elapsed s | CPU cores in latest interval | Mean cores so far / 24 | Native workers alive | Native workers on CPU, latest interval mean | Job groups receiving CPU, latest interval mean | RTX 4090 busy |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for file in sorted(files,key=lambda p:p.stat().st_ctime):
        key=file.name.removesuffix(".activity-live.jsonl")
        with file.open("rb") as stream:
            stream.seek(max(0,file.stat().st_size-8192))
            raw=stream.read().splitlines()
        point=None
        for line in reversed(raw):
            try:point=json.loads(line);break
            except (ValueError,UnicodeDecodeError):pass
        if not point:continue
        state="finished" if (d/(key+".json")).is_file() else "running"
        if state=="finished":
            if key=="S16-cold" and (d/"intervention.json").is_file():
                state="stopped in requeue loop"
            elif (d/(key+".stop-request.json")).is_file():
                state="withdrawn" if key=="S8-cold" else "supervisor stopped"
        gpu=[g["gpu_busy_percent"] for g in point.get("nvidia",[]) if g.get("index")==0 and "gpu_busy_percent" in g]
        lines.append(f"| {key} | {state} | {point['t_s']:.1f} | {point['core_equivalents']:.1f} | {point['avg_cores_so_far']:.2f} | {point['alive_native_workers']} | {point['mean_native_workers_running']:.2f} | {point['mean_groups_receiving_cpu']:.2f} | {str(gpu[0])+'%' if gpu else '—'} |")
    lines+=["","The end of a run often consists of a few slow tests or teardown. Use [the full time series and run averages](runtime-activity.md) to compare complete invocations."]
    tmp=root/"runtime-live.tmp"
    tmp.write_text("\n".join(lines)+"\n",encoding="utf-8")
    tmp.replace(root/"runtime-live.md")


if __name__=="__main__":
    import sys,time
    root=Path(sys.argv[1])
    if "--watch" in sys.argv:
        while not (root/"local-trial-evidence.zip").exists():
            render(root)
            if (root/"ellie-full"/"compatibility-complete.json").is_file():break
            if (root/"ellie-full"/"A16.json").is_file() and not (root/"ellie-full"/"intervention.json").exists():break
            time.sleep(5)
    else:render(root)
