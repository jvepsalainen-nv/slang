"""Test prior-duration file ordering against the default using one binary and 16 workers."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from compare import compare
from host_lock import local_experiment
from parallel_study import measure
from stage import stage


def final_results(path):
    outcomes={}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            event=json.loads(line)
            if event["event"]=="final":
                name=event["case"]
                if name in outcomes:raise ValueError(f"duplicate final result: {name}")
                outcomes[name]=event["status"]
    return outcomes


def run(root, source, native_bin):
    crate=Path(__file__).resolve().parent.parent
    out=root/"schedule-order"
    out.mkdir(exist_ok=True)
    order=root/"matched-full/schedule-from-8.json"
    baseline=root/"matched-full/1-A16.log"
    rounds=[("history","default"),("default","history")]
    protocol=dict(rounds=rounds,workers=16,retries="normal release",native_bin=str(native_bin),
                  order_file=str(order),rank_sha256=hashlib.sha256(order.read_bytes()).hexdigest(),
                  source_revision=subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip(),
                  change="Same executable and independent fresh fixtures. History only changes the order of whole file and unit groups within their initial phases.")
    (out/"protocol.json").write_text(json.dumps(protocol,indent=2))
    env=os.environ.copy()
    env["SLANG_EXTERNAL_DIR"]=str(source/"external")
    with local_experiment():
        build=subprocess.run(["cargo","build","--offline","--locked","--release","--manifest-path",str(crate/"Cargo.toml")],
                             env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        (out/"build.log").write_bytes(build.stdout)
        build.check_returncode()
        exe=out/"slang-test-rs-order.exe"
        shutil.copyfile(crate/"target/release/slang-test-rs.exe",exe)
        (out/"binary-sha256.txt").write_text(hashlib.sha256(exe.read_bytes()).hexdigest())
        rows=[]
        for rep,modes in enumerate(rounds,1):
            maps={}
            for mode in modes:
                key=f"{rep}-{mode}"
                fixture=out/("fixtures-"+key)
                stage(source,fixture)
                stem=out/key
                events=out/(key+"-events.jsonl")
                cmd=[str(exe),"--bin-dir",str(native_bin),"-use-test-server","-server-count","16","--events",str(events)]
                if mode=="history":cmd+=["--schedule-order",str(order)]
                metric,_=measure(fixture,stem,cmd,events)
                parity=compare(baseline,events,out/(key+"-vs-native"))
                maps[mode]=final_results(events)
                rows.append(dict(repetition=rep,mode=mode,metric=metric,vs_native=parity["issues"],
                                 final_verdicts=Counter(maps[mode].values())))
                (out/"results.json").write_text(json.dumps(rows,indent=2))
            names=maps["default"].keys()|maps["history"].keys()
            differences={key:[maps["default"].get(key),maps["history"].get(key)] for key in sorted(names)
                         if maps["default"].get(key)!=maps["history"].get(key)}
            (out/f"{rep}-differences.json").write_text(json.dumps(differences,indent=2))
        return 0


if __name__=="__main__":
    sys.exit(run(*(Path(s).resolve() for s in sys.argv[1:])))
