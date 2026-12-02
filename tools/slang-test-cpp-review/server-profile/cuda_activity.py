"""Trace selected CUDA tests from the 250–255 s interval with CUPTI 13.0.85 on Windows."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

CASES = [
    "tests/language-feature/interfaces/conjunction-assoc-type.slang",
    "tests/language-feature/bit-cast/float-bit-cast.slang",
    "tests/autodiff/non-autodiff-finalize-skip.slang",
    "tests/compute/generics-constrained.slang",
    "tests/language-feature/operator-overload/builtin-operator-fastpath-float.slang",
    "tests/spirv/direct-spirv-control-flow-2.slang",
    "tests/language-feature/constants/integer-corners-u64.slang",
    "tests/language-feature/interfaces/override-default-method.slang",
    "tests/cooperative-matrix/int8-arith.slang",
]


def build(args):
    locator = Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio/Installer/vswhere.exe"
    vs = Path(subprocess.check_output([locator,"-latest","-products","*","-property","installationPath"],text=True).strip())
    source = Path(__file__).with_name("cuda-activity.cpp.in").resolve()
    dll = args.out/"cuda-activity.dll"
    command = ["cl","/nologo","/O2","/EHsc","/std:c++20","/MD","/LD","/Tp"+str(source),
               "/I"+str(args.cupti/"include"),"/I"+str(args.cuda/"include"),"/Fe:"+str(dll)]
    if args.crt_include:
        command.append("/I"+str(args.crt_include))
    batch = args.out/"build.cmd"
    batch.write_text("@echo off\n"+f'call "{vs}/Common7/Tools/VsDevCmd.bat" -arch=x64 -host_arch=x64 >nul\n'
                     +"if errorlevel 1 exit /b 1\n"+subprocess.list2cmdline(command)+"\n")
    subprocess.run([os.environ["COMSPEC"],"/d","/c",str(batch)],cwd=args.out,check=True)
    return dll


def analyze(arm):
    pending, intervals = {}, {}
    for line in (arm/"events.jsonl").open(encoding="utf-8"):
        e = json.loads(line)
        if e["event"] == "dispatch":
            pending[e["request"]] = e
        elif e["event"] == "ack":
            first = pending.pop(e["request"])
            intervals.setdefault(first["pid"],[]).append((first["run"]+1000*first["us"],
                e["run"]+1000*e["us"],e["case"]))
    cases, unassigned, notes = {}, Counter(), {}
    kernels = {}
    for sidecar in (arm/"activity").glob("*.tsv"):
        pid = int(sidecar.stem)
        records = sidecar.read_text(encoding="utf-8",errors="replace").splitlines()
        metadata = [line for line in records if line.startswith("#")]
        notes[pid] = metadata
        anchors = [l.split() for l in metadata if l.startswith("# anchor ")]
        if len(anchors) != 1:
            continue
        _, _, ticks, utc = anchors[0]
        offset = int(utc)-int(ticks)
        for line in records:
            if not line or line.startswith("#"):
                continue
            kind,name,_,begin,end = line.split("\t")
            begin,end = int(begin)+offset,int(end)+offset
            if end <= begin:
                continue
            scope = next(((a,b,c) for a,b,c in intervals.get(pid,[]) if a<=begin<=end<=b),None)
            if not scope:
                unassigned[kind]+=1
                continue
            _,_,case = scope
            if kind == "driver" and not any(s in name for s in ("Synchronize","Memcpy","LaunchKernel","ModuleLoad","LinkComplete","CtxCreate")):
                continue
            if kind == "kernel":
                kernels.setdefault(case,Counter())[name] += (end-begin)/1e6
            totals = cases.setdefault(case,Counter())
            totals[(kind,name) if kind=="driver" else (kind,"device")] += (end-begin)/1e6
    return dict(cases={case:{" ".join(k):v for k,v in totals.items()} for case,totals in cases.items()},
                kernels_ms=kernels,
                acknowledged_calls=[dict(pid=pid,case=case,elapsed_ms=(end-start)/1e6)
                                    for pid,rows in intervals.items() for start,end,case in rows],
                outside_single_ack=dict(unassigned),notes=notes,
                units="sum of elapsed milliseconds per API or device activity, overlapping categories are not additive")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source","harness","candidate","cupti","cuda","out"):
        parser.add_argument("--"+name,type=lambda s:Path(s).resolve(),required=True)
    parser.add_argument("--crt-include",type=lambda s:Path(s).resolve())
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    sys.path.append(str(args.harness))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from stage import stage
    from trial_sampler import measure
    from ledger import compare
    with local_experiment():
        dll = build(args)
        cupti = next((args.cupti/"bin/x86_64").glob("cupti64_*.dll"))
        mask = sum(1<<n for n in performance_cores(8)[1])
        selection = args.out/"selection.txt"
        selection.write_text("\n".join(CASES)+"\n")
        for mode in ("control","traced"):
            arm = args.out/mode
            arm.mkdir()
            fixture = Path(tempfile.mkdtemp(prefix="slang-cuda-trace-"))/"suite"
            stage(args.source,fixture)
            cli = [str(args.candidate),"-use-test-server","-server-count","8","-api","cuda",
                   "-skip-api-detection","-disable-retries","-include-list",str(selection),
                   "--cpp-events",str(arm/"events.jsonl")]
            if mode=="traced":
                sidecar=arm/"activity"
                sidecar.mkdir()
                os.environ.update(CUDA_INJECTION64_PATH=str(dll),SLANG_TRIAL_CUPTI_DLL=str(cupti),
                                  SLANG_TRIAL_CUPTI_DIR=str(sidecar))
            measure(fixture,arm/"run",cli,affinity=mask,deadline_s=180)
        compare(args.out/"control",args.out/"traced")
        data = analyze(args.out/"traced")
        (args.out/"summary.json").write_text(json.dumps(data,indent=2))
        for name in ("control","traced"):
            metric=json.loads((args.out/name/"run.json").read_text())
            if metric["exit_code"] or metric["remaining_after_cleanup"] or metric.get("supervisor_intervention"):
                raise RuntimeError(f"Unclean diagnostic arm {name}")
        if json.loads((args.out/"traced/differences.json").read_text()):
            raise RuntimeError("The diagnostic changed native verdicts")
        if not data["notes"] or any("# flush 0" not in notes or any("dropped_or_unknown" in n or "parse_error" in n for n in notes)
                                    for notes in data["notes"].values()):
            raise RuntimeError("Incomplete native GPU trace")
        if not any("kernel device" in stages for stages in data["cases"].values()):
            raise RuntimeError("No device kernel within a coordinator request; inspect the native trace")
        print("CUDA cases with GPU kernel records:",sum("kernel device" in v for v in data["cases"].values()))


if __name__ == "__main__":
    main()
