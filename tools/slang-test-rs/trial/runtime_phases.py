"""Align full-suite CPU and GPU samples with time spent in native Rust-runner RPCs."""
from bisect import bisect_left
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
from statistics import mean
import sys


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def requests(directory, key):
    offsets = read(directory / (key+".offsets.json"))
    sizes = [size for size, _ in offsets]
    position = 0
    active, spans = {}, []
    with (directory / (key+"-events.jsonl")).open("rb") as stream:
        for line in stream:
            position += len(line)
            e = json.loads(line)
            if e["event"] not in ("dispatch", "rpc"):
                continue
            t = offsets[min(bisect_left(sizes, position), len(sizes)-1)][1]
            identity = e["pid"], e["ordinal"]
            if e["event"] == "dispatch":
                active[identity] = t, e["case"]
            else:
                start, name = active.pop(identity)
                spans.append((start, t, name))
    if active:
        raise ValueError(f"{key} has outstanding requests at exit")
    return spans


def window(start, end, samples, gpus, spans):
    duration = end - start
    cores = running = live = last_t = last_cpu = 0
    for row in samples:
        t, cpu = row["t_s"], row["tree_cpu_s"]
        overlap = max(0, min(t, end)-max(last_t, start))
        if overlap and t > last_t:
            cores += overlap * (cpu-last_cpu)/(t-last_t)
            running += overlap * row["worker_running"]
            live += overlap * row["worker_live"]
        last_t, last_cpu = t, cpu
    families = Counter()
    for a, b, name in spans:
        overlap = min(b, end)-max(a, start)
        if overlap > 0:
            family = name.split("/")[1] if name.startswith("tests/") else "(unit tests)"
            families[family] += overlap
    total = sum(families.values())
    return dict(cores=cores/duration, on_cpu=running/duration, live=live/duration,
                gpu=mean(g for t, g in gpus if start <= t < end),
                in_flight=total/duration, neural_percent=100*families["neural"]/total if total else None)


def render(root):
    lines = ["# Why CPU usage rises partway through the full suite", "",
             "The default file order reaches the neural tests during the second half of execution. A request occupies a worker when its native tool runs or waits. Whole-tree CPU seconds measure how much host CPU actually ran. The windows below use elapsed seconds from coordinator launch.", "",
             "| Coordinator | Window (s) | Mean CPU cores | Native groups alive | Native groups on CPU | Requests in flight | Neural share of request time | GPU busy |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    directory = root / "ellie-full"
    configs = [(directory, key, key, windows) for key, windows in
               (("A8", [(200,300),(300,400)]), ("B8", [(150,200),(200,300)]),
                ("A16", [(100,200),(200,300)]), ("B16", [(50,150),(200,250),(250,300)]))]
    for key in ("1-history","1-default","2-default","2-history"):
        trial = root / "schedule-order"
        if (trial/(key+".json")).is_file():
            configs.append((trial, key, "Rust 16, "+key, [(50,150),(200,250)]))
    startup_rows = []
    for directory, key, name, windows in configs:
        metric = read(directory/(key+".json"))
        wall = metric["parent_wall_s"]
        samples = read(directory/(key+".activity.json"))
        samples.append(dict(samples[-1], t_s=wall, tree_cpu_s=metric["tree_user_cpu_s"]+metric["tree_kernel_cpu_s"]))
        gpus = [(r["t_s"],g["gpu_busy_percent"]) for r in read(directory/(key+".workers.json"))
                for g in r.get("nvidia",[]) if g.get("index")==0 and "gpu_busy_percent" in g]
        spans = requests(directory,key) if (directory/(key+"-events.jsonl")).is_file() else []
        if name == key:
            name = ("C++ " if key[0]=="A" else "Rust ")+key[1:]
            early = window(0,20,samples,gpus,spans)
            first_worker = next(r["t_s"] for r in samples if r["worker_running"])
            first_request = f"{min(s for s,_,_ in spans):.1f}" if spans else "—"
            startup_rows.append(f"| {name} | {early['cores']:.2f} | {first_worker:.1f} | {first_request} |")
            windows = [(0,wall/2),(wall/2,wall),*windows]
        for start,end in windows:
            row = window(start,end,samples,gpus,spans)
            rpc = f"{row['in_flight']:.2f} | {row['neural_percent']:.0f}%" if spans else "— | —"
            lines.append(f"| {name} | {start:.0f}–{end:.0f} | {row['cores']:.2f} | {row['live']:.2f} | "
                         f"{row['on_cpu']:.2f} | {rpc} | {row['gpu']:.0f}% |")
    lines += ["", "A test can execute compilation, host-side driver code and GPU work within one render-test request. The traces measure those requests end to end. Per-function CPU stacks would be needed to assign the host cost between the compiler, the driver and other native code.",
              "", "The baseline chart uses disabled outer retries. The optional history-order experiment uses normal retries and its own Rust binary in both modes. Within each experiment, look at how the same worker ceiling behaves as the mix of tests changes. GPU busy samples cover the entire adapter. The CPU and worker snapshots are sampled roughly every 250 ms, the GPU every two seconds, and Rust request boundaries are estimated from event log sizes sampled every 100 ms. Native C++ has no equivalent per-request timing trace in this series."]
    lines += ["", "## Why Rust dispatch starts later", "",
              "C++ enumerates filenames and starts its worker pool. Each worker reads the directives and executes the file it claims. The Rust prototype walks and sorts paths, then one coordinator thread reads, parses and filters the whole tree before any tests dispatch. At eight and sixteen workers the first native server observed may be the capability probe. The separate first-dispatch column comes from the Rust request ledger.",
              "", "| Run | Mean CPU cores, first 20 s | First native group sampled on CPU, s | First recorded test dispatch, s |",
              "|---|---:|---:|---:|", *startup_rows, "",
              "Four instrumented full runs break down this time by phase. Serial file reading, parsing and selection dominated. The low CPU time indicates waiting during startup. The timer combines these operations and cannot identify the specific filesystem or OS component. [Measured startup phase breakdown](ideal-runtime.md)"]
    io_path=root/"four-workers/pinned/B4-startup-io-second.json"
    if io_path.is_file():
        io=read(io_path)
        age=(datetime.fromisoformat(io["observed"])-datetime.fromisoformat(io["CreationDate"])).total_seconds()
        cpu=(io["UserModeTime"]+io["KernelModeTime"])/1e7
        lines+=["",f"At {age:.1f} s in the separate four-core Rust run, Windows reported {io['ReadOperationCount']:,} read operations, {io['ReadTransferCount']/2**20:.2f} MiB transferred and {cpu:.2f} s of coordinator CPU time. The adjacent 250 ms worker snapshots still showed zero native workers. These are process I/O counters across all handles. They do not measure physical disk reads or reveal which filesystem filter handled them. [Windows process counters](four-workers/pinned/B4-startup-io-second.json)"]
    (root/"runtime-phases.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    render(Path(sys.argv[1]))
