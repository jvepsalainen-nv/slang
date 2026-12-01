"""Repeat a fixed real CPU/LLVM workload in alternate orders, including a native batching control."""
import argparse
from collections import Counter
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import time
from compare import compare
from stage import stage

PREFIX="tests/initializer-list/"
BATCH_SIZE=4
def native_batches(args):
    groups=json.loads(args.manifest.read_text())
    def work(entry):
        idx,files=entry
        base=args.out/f"batch-{idx}"
        cli=[str(args.bin/"slang-test.exe"),"-api",args.api_mask,"-disable-retries","-use-test-server","-server-count","1",*files]
        with base.with_suffix(".log").open("wb") as stream:
            return subprocess.run(cli,stdout=stream,stderr=subprocess.STDOUT).returncode
    args.out.mkdir()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(work,enumerate(groups)))
    # The supervisor captures the full process tree and receives the child verdicts here.
    for i in range(len(groups)):
        sys.stdout.buffer.write((args.out/f"batch-{i}.log").read_bytes())
    return int(any(results))

def run(args):
    args.source=args.source.resolve();args.rust=args.rust.resolve();args.bin=args.bin.resolve();args.out=args.out.resolve()
    args.out.mkdir(parents=True,exist_ok=False)
    orders=["ABCN","NCBA","BCNA","ANCB","CNAB"]
    hashes={}
    for binary in (args.bin/"slang-test.exe",args.bin/"test-server.exe",args.rust):
        with binary.open("rb") as stream:hashes[str(binary)]=hashlib.file_digest(stream,"sha256").hexdigest()
    (args.out/"protocol.json").write_text(json.dumps(dict(prefix=args.prefix,api_mask=args.api_mask,
        workers=4,gpu_limit=4,batch_size=BATCH_SIZE,orders=orders,retries=False,binary_sha256=hashes,
        source=subprocess.check_output(["git","-C",str(args.source),"rev-parse","HEAD"],text=True).strip(),
        fixtures="separate by arm, reused for that arm across warm-cache repetitions"),indent=2))
    for arm in "ABCN":stage(args.source,args.out/("fixtures-"+arm))
    dry=subprocess.check_output([str(args.bin/"slang-test.exe"),"-dry-run","-api",args.api_mask,args.prefix],
        cwd=args.out/"fixtures-A").decode(errors="replace")
    keyed={}
    for line in dry.splitlines():
        case=line.strip().replace("\\","/")
        # Native dry-run spells the first directive ".0". The actual reporter omits that suffix.
        case=re.sub(r"(\.slang)\.0(?=\s+\(|$)",r"\1",case)
        if case.startswith(args.prefix):keyed.setdefault(case.split(".slang",1)[0]+".slang",[]).append(case)
    batches=[];current=[];count=0
    for path,ids in sorted(keyed.items()):
        if count>=BATCH_SIZE:batches.append(current);current=[];count=0
        current.append(path);count+=len(ids)
    if current:batches.append(current)
    if not batches:raise RuntimeError("empty native batch manifest")
    manifest=args.out/"batches.json";manifest.write_text(json.dumps(batches,indent=2))
    (args.out/"native-ids.json").write_text(json.dumps(keyed,indent=2))
    expected={case for ids in keyed.values() for case in ids}
    rows=[];outcomes={}
    for n,order in enumerate(orders,1):
        for arm in order:
            root=args.out/("fixtures-"+arm)
            stem=args.out/f"{n}-{arm}"
            cli=["-api",args.api_mask,"-disable-retries","-use-test-server","-server-count","4",args.prefix]
            if arm=="A":cmd=[str(args.bin/"slang-test.exe"),*cli]
            elif arm=="N":cmd=[sys.executable,str(Path(__file__).resolve()),"batch",str(args.bin),str(manifest),str(args.out/f"{n}-native-batches"),"--api-mask",args.api_mask]
            else:
                cmd=[str(args.rust),"--bin-dir",str(args.bin),*cli,"--events",str(stem.with_suffix(".jsonl"))]
                if arm=="C":cmd+=["--batch-size",str(BATCH_SIZE),"--cpu-workers","4","--gpu-workers","4"]
            subprocess.run([sys.executable,str(Path(__file__).with_name("measure_windows.py")),str(root),str(stem),*cmd])
            metric=json.loads(stem.with_suffix(".json").read_text())
            log=stem.with_suffix(".log").read_text(encoding="utf-8",errors="replace")
            ids=[(k.replace("\\","/"),v.lower()) for v,k in re.findall(r"^(passed|FAILED|failed\(expected\)|ignored) test: '([^']+)'",log,re.M)]
            outcomes[n,arm]=dict(ids)
            rows.append(dict(repetition=n,arm=arm,order=order,cases=len(ids),verdicts=dict(Counter(v for k,v in ids)),manifest_match=len(ids)==len(expected) and set(dict(ids))==expected,**metric))
    for row in rows:
        n=row["repetition"];arm=row["arm"]
        row["matches_native_verdicts"]=outcomes[n,arm]==outcomes[n,"A"]
    summary={a:dict(median_wall_s=statistics.median(r["wall_s"] for r in rows if r["arm"]==a),
        median_peak_job_commit_bytes=statistics.median(r["peak_job_commit_bytes"] for r in rows if r["arm"]==a)) for a in "ABCN"}
    (args.out/"results.json").write_text(json.dumps(dict(expected_ids=len(expected),rows=rows,summary=summary),indent=2))
    return int(any(not row["manifest_match"] or not row["matches_native_verdicts"] or row["surviving_descendants"] for row in rows))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    subs=p.add_subparsers(dest="action",required=True)
    b=subs.add_parser("batch");r=subs.add_parser("run")
    for arg in ("bin","manifest","out"):b.add_argument(arg,type=Path)
    for arg in ("source","bin","rust","out"):r.add_argument(arg,type=Path)
    for sub in (b,r):sub.add_argument("--api-mask",default="cpu+llvm")
    r.add_argument("--prefix",default=PREFIX)
    a=p.parse_args()
    if a.action=="batch":sys.exit(native_batches(a))
    from host_lock import local_experiment
    with local_experiment():sys.exit(run(a))
