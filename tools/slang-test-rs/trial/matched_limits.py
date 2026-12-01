"""Compare coordinators at identical worker limits on Windows, with stock native tools."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess

from compare import compare
from parallel_study import measure, read, trace
from stage import stage


def validate_calibration(out, metric):
    if metric["exit_code"] not in (0, 1):
        raise RuntimeError(f"Uncapped coordinator exited with status {metric['exit_code']}")
    reference = out.parent / "matched-full"
    stem = out / "calibration-vs-frozen"
    compare(out / "native-uncapped.log", reference / "1-B8-events.jsonl", stem)

    def native_finals(path):
        with path.open(encoding="utf-8") as stream:
            return {r["case"]: r["native"] for r in map(json.loads, stream) if r["native"]}

    stock = native_finals(reference / "1-parity-8.jsonl")
    rebuilt = native_finals(stem.with_suffix(".jsonl"))
    changed = {case: [stock[case], rebuilt[case]] for case in sorted(stock.keys() & rebuilt.keys())
               if stock[case] != rebuilt[case]}
    calibration = dict(stock_ids=len(stock), rebuilt_ids=len(rebuilt),
                       missing=sorted(stock.keys() - rebuilt.keys()), extra=sorted(rebuilt.keys() - stock.keys()),
                       repeated=sorted(case for case, finals in rebuilt.items() if len(finals) != 1),
                       changed_verdicts=changed)
    (out / "calibration.json").write_text(json.dumps(calibration, indent=2), encoding="utf-8")
    if not stock or calibration["missing"] or calibration["extra"] or calibration["repeated"]:
        raise RuntimeError("Uncapped coordinator did not produce the stock native case IDs exactly once")


def compiler_files(ledger):
    groups=defaultdict(list)
    with ledger.open(encoding="utf-8") as stream:
        for line in stream:
            e=json.loads(line)
            if e["event"]=="manifest" and e["file"].startswith("tests/"):
                groups[e["file"]].append(e)
    # Choose whole files structurally, before timing, without inspecting expected or actual verdicts.
    allowed={"SIMPLE","SIMPLE_EX","SIMPLE_LINE","COMPILE","CROSS_COMPILE","COMPARE_HLSL","COMPARE_DXIL"}
    return {f:[c["case"] for c in cs] for f,cs in sorted(groups.items())
            if all(c["command"] in allowed and not c["required"] for c in cs)}


def run(args):
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    opts=[]
    expected=None
    if args.experiment=="compile":
        selected=compiler_files(args.manifest)
        included=out/"include-files.txt"
        included.write_text("\n".join(selected)+"\n")
        expected={case for cases in selected.values() for case in cases}
        if len(expected)<16:
            raise ValueError("too few compiler cases for the 16-worker test")
        (out/"expected-ids.json").write_text(json.dumps(sorted(expected)))
        opts=["-include-list",str(included),"-disable-retries"]
        orders=[["A8","B8","B16","A16","A4","B4"],
                ["B4","A4","A16","B16","B8","A8"]]
    elif args.experiment=="full":
        orders=[["A16","B16","B4","A4","A8","B8"]]
    elif args.experiment=="docs":
        opts=["-test-dir","docs/generated/tests","-expected-failure-list","docs/generated/tests/_meta/expected-failures.txt"]
        orders=[["B16","A16","A8","B8"]]
    else:
        if not args.native or not args.gpu:
            raise ValueError("class-limited comparison needs a trial C++ coordinator and GPU limit")
        orders=[["B8","A8"]]
    via=args.native.resolve() if args.native else args.bin/"slang-test.exe"
    binaries=[via,args.rust,args.bin/"slangc.exe",args.bin/"test-server.exe"]
    hashes={}
    for binary in binaries:
        with binary.open("rb") as f:
            hashes[str(binary)]=hashlib.file_digest(f,"sha256").hexdigest()
    revision=subprocess.check_output(["git","-C",str(args.source),"rev-parse","HEAD"],text=True).strip()
    proto=dict(experiment=args.experiment,orders=orders,shared_flags=opts,fixture_revision=revision,hashes=hashes,
               total_workers="suffix after A/B",gpu_limit=args.gpu,worker_lifetime="persistent",native=str(via),
               roots="new fixture per invocation",expected_cases=len(expected) if expected else None)
    (out/"protocol.json").write_text(json.dumps(proto,indent=2))
    rows=[]
    if args.experiment=="class":
        cwd=out/"fixtures-native-uncapped"
        stage(args.source,cwd)
        env=os.environ.copy()
        env.pop("SLANG_TRIAL_GPU_LIMIT",None)
        metric,_=measure(cwd,out/"native-uncapped",[str(via),"-use-test-server","-server-count","8"],env=env)
        (out/"native-uncapped-metric.json").write_text(json.dumps(metric,indent=2))
        validate_calibration(out, metric)
    for rep,order in enumerate(orders,1):
        for config in order:
            arm, workers=config[0],config[1:]
            key=f"{rep}-{config}"
            cwd=out/("fixtures-"+key)
            stage(args.source,cwd)
            stem,events=out/key,out/f"{key}-events.jsonl"
            cmd=[str(via if arm=="A" else args.rust),"-use-test-server","-server-count",workers,*opts]
            if arm=="B":
                cmd+=["--bin-dir",str(args.bin),"--events",str(events)]
                if args.gpu:
                    cmd+=["--gpu-workers",str(args.gpu),"--cpu-workers",workers]
            env=os.environ.copy()
            if args.gpu and arm=="A":
                classes=out/"shared-classes.tsv"
                with (out/"1-B8-events.jsonl").open(encoding="utf-8") as src, classes.open("w",encoding="utf-8") as dst:
                    for line in src:
                        e=json.loads(line)
                        if e["event"]=="manifest":
                            dst.write(f"{int(bool(e['required'] & (1|2|4|8|32|64)))}\t{e['case']}\n")
                env["SLANG_TRIAL_CLASS_FILE"]=str(classes)
                env["SLANG_TRIAL_GPU_LIMIT"]=str(args.gpu)
            metric,offsets=measure(cwd,stem,cmd,events if arm=="B" else None,env=env)
            row=dict(repetition=rep,arm=arm,workers=int(workers),metric=metric)
            if arm=="A" and args.gpu:
                observed=re.findall(r"^trial native GPU cap=(\d+) peak=(\d+) admissions=(\d+) native-only=(\d+)$",
                    stem.with_suffix(".log").read_text(encoding="utf-8",errors="replace"),re.M)
                if len(observed)!=1 or int(observed[0][0])!=args.gpu or int(observed[0][1])!=args.gpu:
                    raise RuntimeError(f"native GPU limit validation failed: {observed}")
                row["native_gpu_observed"]=dict(zip(("limit","peak","admissions","unknown"),map(int,observed[0])))
                compare((out/"native-uncapped.log"),out/"1-B8-events.jsonl",out/"parity-native-uncapped")
            if arm=="B":
                row["trace"]=trace(events,offsets)
                if expected is not None:
                    with events.open(encoding="utf-8") as stream:
                        got=set()
                        tools=set()
                        for line in stream:
                            e=json.loads(line)
                            if e["event"]=="final":got.add(e["case"])
                            if e["event"]=="dispatch":tools.add((e["method"],e["params"].get("toolName")))
                    row["fixture_ids_exact"]=got==expected
                    row["observed_tools"]=sorted(tools)
            rows.append(row)
            a,b=out/f"{rep}-A{workers}",out/f"{rep}-B{workers}"
            if a.with_suffix(".json").exists() and b.with_suffix(".json").exists():
                s=compare(a.with_suffix(".log"),out/f"{rep}-B{workers}-events.jsonl",out/f"{rep}-parity-{workers}")
                for r in rows:
                    if r["workers"]==int(workers) and r["repetition"]==rep:
                        r["parity"]={k:s[k] for k in ("native_final_ids","rust_final_ids","issues","native","rust")}
            (out/"results.json").write_text(json.dumps(rows,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("experiment",choices=["full","docs","compile","class"])
    for k in ("source","bin","rust","out"):p.add_argument(k,type=Path)
    p.add_argument("--manifest",type=Path)
    p.add_argument("--native",type=Path)
    p.add_argument("--gpu",type=int)
    args=p.parse_args()
    args.bin=args.bin.resolve();args.source=args.source.resolve();args.rust=args.rust.resolve()
    from host_lock import local_experiment
    with local_experiment():
        run(args)
