"""Compare Ellie's published Slang Test Interceptor with both coordinators on the full Windows tree."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from compare import compare
from host_lock import local_experiment
from parallel_study import measure, read, trace
from stage import stage
from sti_watch import Watch

REV="0308da67cd6a904a839c28cd661c1b8f2098c9d8"
ASSET_SHA="91b8567fda73a4b36ed5d7fcd58bbd7a30de73093d0efb5e25c846b9018708ba"
EVENT=re.compile(r"^.*? (passed|failed|ignored) (.+) duration_ms=(\d+)$")


def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()


@contextmanager
def private_timing_state(out):
    # The published Windows binary uses the Windows Known Folder API and has no cache path flag.
    # A temporary junction at an unused application path keeps the real binary and private cache.
    target=out/"timing-state"
    target.mkdir()
    link=Path(os.environ["LOCALAPPDATA"])/"slang-test-interceptor"
    if os.path.lexists(link):
        yield None  # --no-timing-cache never saves or changes existing application data.
        return
    env=dict(os.environ,STI_TRIAL_LINK=str(link),STI_TRIAL_TARGET=str(target))
    subprocess.run(["powershell","-NoProfile","-Command",
                    "New-Item -ErrorAction Stop -ItemType Junction -Path $env:STI_TRIAL_LINK -Target $env:STI_TRIAL_TARGET | Out-Null"],
                   env=env,check=True)
    try:
        if not link.is_junction() or not link.samefile(target):raise RuntimeError("unexpected STI state path")
        yield target
    finally:
        if link.is_junction() and link.samefile(target):link.rmdir()


def events_csv(path):
    results=defaultdict(list);kinds=Counter();errors=[]
    with path.open(encoding="utf-8-sig",newline="") as stream:
        for row in csv.DictReader(stream):
            kind=row["event"];kinds[kind]+=1
            if kind=="test":
                match=EVENT.match(row["details"])
                if match:results[match[2]].append(match[1])
                else:errors.append(row["details"][:300])
    return results,dict(kinds),errors


def batch_accounting(path):
    active={};counts=Counter();examples=[]
    def canonical(name):
        return re.sub(r"(\.(?:slang|hlsl|glsl|wgsl))\.0(?=\s|$)",r"\1",name.strip())
    with path.open(encoding="utf-8-sig",newline="") as src:
        for row in csv.DictReader(src):
            value=row["details"];thread=value.partition(" ")[0]
            if row["event"]=="batch_start" and " items=[" in value:
                items=value.split(" items=[",1)[1].removesuffix("]")
                requests=[canonical(x) for x in re.findall(r"(.+?)\([0-9.]+s\)(?: |$)",items)]
                active[thread]=set(requests)
                counts["batch_starts"]+=1;counts["listed_requests"]+=len(requests)
            elif row["event"]=="test" and thread in active:
                m=EVENT.match(value)
                if m and canonical(m[2]) not in active[thread]:
                    counts["events_outside_batch_list"]+=1
                    if len(examples)<5:
                        base=m[2].split(" (")[0]
                        related=sorted(n for n in active[thread] if n.startswith(base.split(".slang")[0]+".slang"))
                        if related:examples.append(dict(observed=m[2],requested=related[:5]))
            elif row["event"]=="batch_end":active.pop(thread,None)
    return dict(counts=counts,examples=examples)


def reconcile(out,rows):
    for w in (8,16):
        a,b=out/f"A{w}.log",out/f"B{w}-events.jsonl"
        if not (out/f"A{w}.json").exists() or not (out/f"B{w}.json").exists():continue
        ledger=out/f"native-rust-{w}"
        if not ledger.with_suffix(".json").exists():compare(a,b,ledger)
        native={}
        with ledger.with_suffix(".jsonl").open(encoding="utf-8") as f:
            for line in f:
                e=json.loads(line)
                if e["native"]:native[e["case"]]=e["native"][-1]
        for r in rows:
            if r["workers"]!=w or r["arm"]!="S" or "parity" in r:continue
            key=r["key"];raw,kinds,invalid=events_csv(out/f"{key}-events.csv");issues=Counter();dist=Counter()
            with (out/f"native-{key}-parity.jsonl").open("w",encoding="utf-8") as dst:
                for case in sorted(set(native)|set(raw)):
                    ref=native.get(case);outcomes=raw.get(case,[])
                    flags=[]
                    if not outcomes:flags.append("missing-STI-result")
                    if ref is None:flags.append("STI-only")
                    if len(outcomes)>1:flags.append("repeated-STI-result")
                    if outcomes and ref is not None and outcomes[-1]!=ref:flags.append("changed-verdict")
                    issues.update(flags)
                    if outcomes:dist[outcomes[-1]]+=1
                    dst.write(json.dumps(dict(case=case,native=ref,sti=outcomes,issues=flags))+"\n")
            r["batch_audit"]=batch_accounting(out/f"{key}-events.csv")
            r["parity"]=dict(native_ids=len(native),sti_ids=len(raw),sti_reported_occurrences=sum(map(len,raw.values())),
                             sti_by_final=dist,issues=issues,event_types=kinds,malformed_test_events=invalid[:30])


def run(args):
    with local_experiment():
        if args.after:
            while not args.after.is_file():time.sleep(2)
        out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
        archive=args.sti.parent.parent/"sti-x86_64-pc-windows-msvc.zip"
        if sha(archive)!=ASSET_SHA:raise RuntimeError("STI release hash mismatch")
        native=args.bin/"slang-test.exe"
        with private_timing_state(out) as state:
            # One cold training run, then alternate order at equal limits using the same fixed cache
            # snapshot for both warm measurements. Native outer retries are disabled in all arms.
            orders=["S16-cold","A8","B8","S8-warm","S16-warm","B16","A16"]
            if state is None:orders=["S16-cold","A8","B8","S8-cold","B16","A16"]
            storage=state/"timing.json" if state else None
            initial=out/"trained-timings.json"
            (out/"protocol.json").write_text(json.dumps(dict(upstream=REV,asset_sha256=ASSET_SHA,
                binary_hashes={str(p):sha(p) for p in (native,args.rust,args.sti,args.bin/"test-server.exe")},
                corpus="unfiltered default tests plus native units",order=orders,outer_retries=False,
                native_worker="test-server",extra_gpu_cap=False,private_timing_state=bool(state),
                warnings="STI dry-run discovery and early API filtering are audited against the stock native final ledger."),indent=2))
            rows=[]
            for key in orders:
                arm=key[0];w=int(re.match(r"\D(\d+)",key)[1])
                cwd=out/("fixtures-"+key);stage(args.source,cwd)
                stem=out/key;rust_events=None
                cache_before=cache_after=None
                if arm=="S":
                    if storage and key.endswith("-warm"):
                        if not initial.exists():raise RuntimeError("training did not produce the private timing cache")
                        shutil.copyfile(initial,storage)
                    if storage and storage.exists():cache_before=sha(storage)
                    cmd=[str(args.sti),"--slang-test",str(native),"-C",str(cwd),"-j",str(w),"--retries","0",
                         "--diff","none","--color","never","--event-log",str(out/f"{key}-events.csv")]
                    if state is None:cmd.append("--no-timing-cache")
                    cmd+=["--","-use-test-server","-server-count","1"]
                else:
                    cmd=[str(native if arm=="A" else args.rust),"-use-test-server","-server-count",str(w),"-disable-retries"]
                    if arm=="B":
                        rust_events=out/f"{key}-events.jsonl"
                        cmd+=["--bin-dir",str(args.bin),"--events",str(rust_events)]
                watcher=Watch(stem,out/f"{key}-events.csv") if arm=="S" else None
                metric,offsets=measure(cwd,stem,cmd,rust_events,observe=watcher)
                intervention=metric.get("supervisor_intervention") or {}
                item=intervention.get("item")
                known_warning="warning: Metal compiler not found; -validate-with-downstream-compiler is removed from SIMPLE tests with -target metal"
                if key=="S16-cold" and item==known_warning:
                    (out/"intervention.json").write_text(json.dumps(dict(run=key,warning=item,
                        outcome="stopped after repeated assignment of a discovery diagnostic",
                        reason=intervention["reason"]),indent=2))
                row=dict(key=key,arm=arm,workers=w,metric=metric)
                if arm=="B":row["trace"]=trace(rust_events,offsets)
                if arm=="S":
                    if storage and storage.exists():
                        cache_after=sha(storage)
                        if key.endswith("-cold"):shutil.copyfile(storage,initial)
                    row["cache_before"]=cache_before;row["cache_after"]=cache_after
                    outcomes,kinds,invalid=events_csv(out/f"{key}-events.csv")
                    row["reported_ids"]=len(outcomes);row["events"]=kinds;row["invalid_test_events"]=len(invalid)
                    if key.endswith("-cold") and (not outcomes or (storage and not initial.exists())):
                        # Keep independent reference measurements and avoid calling a cache-less rerun warm.
                        orders[:]=[k for k in orders if not k.endswith("-warm")]
                        if "S8-cold" not in orders:orders.append("S8-cold")
                    if key=="S16-cold" and (out/"intervention.json").exists():
                        orders[:]=[k for k in orders if k==key or not k.startswith("S")]
                rows.append(row);reconcile(out,rows)
                (out/"results.json").write_text(json.dumps(rows,indent=2))
    (out/"reference-complete.json").write_text(json.dumps({"completed_reference_arms":True}))
    if (out/"intervention.json").is_file():
        from ellie_compat import run as recover
        recover(args)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("source","bin","rust","sti","out"):p.add_argument(k,type=Path)
    p.add_argument("--after",type=Path)
    a=p.parse_args()
    for k in ("source","bin","rust","sti","out"):setattr(a,k,getattr(a,k).resolve())
    run(a)
