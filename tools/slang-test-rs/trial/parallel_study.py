"""Isolate worker recycling and GPU concurrency on the Windows workstation."""
import argparse
from bisect import bisect_left
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from compare import compare
from stage import stage

GPU_MASK = 1 | 2 | 4 | 8 | 32 | 64
HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def trace(events, offsets=None):
    """Absence of time samples permits event counts only. Never infer GPU hardware utilization."""
    manifest, inflight, final = {}, {}, {}
    histogram, stops, faults = Counter(), Counter(), Counter()
    dispatched = gpu_requests = starts = attempts = 0
    durations = [0.0, 0.0]
    cutoff = [pair[0] for pair in offsets] if offsets else []
    previous_time = 0.0
    previous_offset = 0
    with events.open("rb") as stream:
        for raw in stream:
            previous_offset += len(raw)
            e = json.loads(raw)
            kind = e["event"]
            if kind == "manifest":
                manifest[e["case"]] = bool(e["required"] & GPU_MASK)
            elif kind in ("rpc", "dispatch"):
                if offsets:
                    stamp = offsets[min(bisect_left(cutoff, previous_offset), len(cutoff)-1)][1]
                    elapsed = stamp - previous_time
                    durations[0] += elapsed * len(inflight)
                    durations[1] += elapsed * sum(inflight.values())
                    previous_time = stamp
                key = (e["pid"], e["ordinal"])
                if kind == "dispatch":
                    if key in inflight:
                        raise ValueError(f"duplicate outstanding RPC {key}")
                    inflight[key] = manifest[e["case"]]
                    dispatched += 1
                    gpu_requests += inflight[key]
                    histogram[len(inflight)] += 1
                else:
                    del inflight[key]
                    if e.get("error"):
                        faults[e["case"]] += 1
            elif kind == "worker_start":
                starts += 1
            elif kind == "worker_stop":
                stops[e["reason"] if e["reason"] in ("batch boundary", "phase complete") else "fault"] += 1
            elif kind == "attempt":
                attempts += 1
            elif kind == "final":
                if e["case"] in final:
                    raise ValueError(f"duplicate final verdict {e['case']}")
                final[e["case"]] = e["status"]
    if inflight:
        raise ValueError(f"{len(inflight)} RPCs lack a closing record")
    return dict(cases=len(final), statuses=Counter(final.values()), attempts=attempts, rpc=dispatched,
                gpu_class_rpc=gpu_requests, worker_starts=starts, stops=stops, rpc_faults=sum(faults.values()),
                final_digest=hashlib.sha256(json.dumps(sorted(final.items())).encode()).hexdigest(),
                peak_outstanding_rpc=max(histogram, default=0), outstanding_at_dispatch=histogram,
                rpc_slot_seconds=durations if offsets else None)


def measure(cwd, stem, cmd, events=None, env=None, observe=None, affinity=None):
    supervisor = [sys.executable, str(HERE/"measure_windows.py")]
    if affinity is not None:
        supervisor += ["--job-affinity", hex(affinity)]
    supervisor += [str(cwd), str(stem), *cmd]
    offsets = []
    start = time.perf_counter()
    next_observation=start
    with subprocess.Popen(supervisor, env=env) as child:
        while child.poll() is None:
            if observe and time.perf_counter()>=next_observation:
                observe()
                next_observation=time.perf_counter()+2
            if events and events.exists():
                size = events.stat().st_size
                if size and (not offsets or offsets[-1][0] != size):
                    offsets.append((size, time.perf_counter()-start))
            time.sleep(.1)
    result = read(stem.with_suffix(".json"))
    if events:
        size = events.stat().st_size
        if not offsets or offsets[-1][0] != size:
            offsets.append((size, time.perf_counter()-start))
        stem.with_suffix(".offsets.json").write_text(json.dumps(offsets))
    return result, offsets


def full(args):
    out = args.out
    prior = args.baseline
    original = read(prior/"inputs.json")
    with args.rust.open("rb") as binary:
        digest = hashlib.file_digest(binary,"sha256").hexdigest()
    if digest not in original["hashes"].values():
        raise ValueError("use the exact Rust executable from the original full run")
    hashes_by_name = {Path(path).name: value for path, value in original["hashes"].items()}
    for name in ("slang-test.exe", "test-server.exe", "slangc.exe"):
        with (args.bin/name).open("rb") as binary:
            if hashlib.file_digest(binary,"sha256").hexdigest() != hashes_by_name[name]:
                raise ValueError(f"{name} differs from the original full run")
    revision = subprocess.check_output(["git","-C",str(args.source),"rev-parse","HEAD"],text=True).strip()
    if revision != original["revision"]:
        raise ValueError("fixture revision differs from the original full run")
    out.mkdir(parents=True,exist_ok=False)
    (out/"protocol.json").write_text(json.dumps(dict(baseline=str(prior), fixture_revision=revision,
        candidate_sha256=digest, workers=8, order=["persistent-4","recycle-8"],
        batch_cases=128, sample_interval_s=.1),indent=2))
    rows = {}
    for arm, name in [("B","persistent-8"),("C","recycle-4")]:
        rows[name] = dict(metrics=read(prior/f"{arm}.json"), trace=trace(prior/f"{arm}-events.jsonl"))
    for name,gpu,batch in (("persistent-4",4,False),("recycle-8",8,True)):
        cwd = out/("fixtures-"+name)
        stage(args.source,cwd)
        stem, events = out/name, out/f"{name}-events.jsonl"
        cmd = [str(args.rust), "-use-test-server", "-server-count","8","--bin-dir",str(args.bin),
               "--gpu-workers",str(gpu),"--cpu-workers","8","--events",str(events)]
        if batch:
            cmd += ["--batch-size","128"]
        metric, offsets = measure(cwd,stem,cmd,events)
        ledger = compare(prior/"A.log",events,out/("parity-"+name))
        rows[name] = dict(metrics=metric, trace=trace(events,offsets), native_parity=ledger["issues"])
        (out/"factorial.json").write_text(json.dumps(rows,indent=2))


def scaling(args):
    out = args.out
    out.mkdir(parents=True,exist_ok=False)
    prefix = "tests/autodiff-dstdlib/"
    orders = [["A1","B1","B4","A4","A8","B8","B16","A16"],
              ["A16","B16","B8","A8","A4","B4","B1","A1"],
              ["B4","A4","A16","B16","A1","B1","B8","A8"]]
    (out/"protocol.json").write_text(json.dumps(dict(prefix=prefix,orders=orders,
        retries=False, batch=False, gpu_cap="worker count", host_cache="warm", fresh_fixture_per_run=True),indent=2))
    rows=[]
    for rep,order in enumerate(orders,1):
        for config in order:
            arm, workers = config[0], config[1:]
            name = f"{rep}-{config}"
            cwd = out/("fixtures-"+name)
            stage(args.source,cwd)
            stem, events = out/name, out/f"{name}-events.jsonl"
            cmd=[str(args.bin/"slang-test.exe" if arm=="A" else args.rust),"-use-test-server",
                 "-server-count",workers,"-disable-retries",prefix]
            if arm=="B":
                cmd+=["--bin-dir",str(args.bin),"--events",str(events)]
            metric, offsets = measure(cwd,stem,cmd,events if arm=="B" else None)
            rows.append(dict(rep=rep,config=config,metrics=metric,
                             trace=trace(events,offsets) if arm=="B" else None))
        for workers in ("1","4","8","16"):
            parity=compare(out/f"{rep}-A{workers}.log",out/f"{rep}-B{workers}-events.jsonl",
                           out/f"{rep}-parity-{workers}")
            for row in rows:
                if row["rep"] == rep and row["config"]=="B"+workers:
                    row["parity"] = parity["issues"]
        (out/"scaling.json").write_text(json.dumps(rows,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("experiment",choices=["full","scale"])
    for key in ("source","bin","rust","out"):
        p.add_argument(key,type=Path)
    p.add_argument("--baseline",type=Path)
    args=p.parse_args()
    for key in ("source","bin","rust","out"):
        setattr(args,key,getattr(args,key).resolve())
    if args.experiment=="full":
        if not args.baseline:p.error("full requires --baseline")
        full(args)
    else:
        scaling(args)
