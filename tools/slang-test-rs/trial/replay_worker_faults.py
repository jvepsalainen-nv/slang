"""Replay natural compiler RPC losses against the stock native worker on fresh fixtures."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from host_lock import local_experiment
from parallel_study import measure
from stage import stage
from worker_stdout import analyze_wire, frame


def has_surrogate(value):
    if isinstance(value,str):
        return any(0xd800<=ord(c)<=0xdfff for c in value)
    if isinstance(value,dict):
        return any(has_surrogate(k) or has_surrogate(v) for k,v in value.items())
    return isinstance(value,list) and any(map(has_surrogate,value))


def capture(out, binary, name):
    calls = json.loads((out/(name+".requests.json")).read_text())
    env=dict(os.environ,PATH=str(binary.parent)+os.pathsep+os.environ.get("PATH",""))
    for key in ("DIE","GARBLE","KILL"):
        env.pop(f"SLANG_TEST_SERVER_{key}_ON_REQUEST",None)
    cmd=[str(binary),"-parent-pid",str(os.getpid())]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env) as worker:
        try:
            stdout, stderr=worker.communicate(b"".join(map(frame,calls)),timeout=120)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.communicate()
            raise
        record=dict(pid=worker.pid,exit=worker.returncode,exit_hex=hex(worker.returncode & 0xffffffff),stdout_bytes=len(stdout),stderr_bytes=len(stderr))
    for key,raw in (("stdout",stdout),("stderr",stderr)):
        (out/(name+"."+key+".log")).write_bytes(raw)
    try:
        parsed=analyze_wire(stdout)
        record.update(reply_ids=[r["id"] for r in parsed["replies"]],unframed_bytes=parsed["unframed_bytes"],
                      contains_unpaired_surrogate=has_surrogate(parsed["replies"]))
    except (ValueError,UnicodeDecodeError) as err:
        record["framing_error"]=str(err)
    (out/(name+".wire.json")).write_text(json.dumps(record,indent=2))


def run(root, source, binary):
    out=root/"natural-worker-faults"
    out.mkdir(exist_ok=True)
    faults={}
    for folder in ("matched-full","matched-docs"):
        data=json.loads((root/folder/"1-parity-16.json").read_text())
        for fault in data["transport_faults"]:
            if fault.get("method")=="tool":
                faults[fault["case"]]=dict(method=fault["method"],params=fault["params"])
    scenarios={"control":dict(method="tool",params={"toolName":"slangc","args":["-version"]})}
    scenarios.update({Path(key).stem:value for key,value in faults.items()})
    (out/"protocol.json").write_text(json.dumps(dict(binary=str(binary),sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
        cases=list(faults),fault_injection=False,fresh_worker_per_case=True,
        expectation="The control returns a framed version reply. Observe whether each frozen failure closes stdout, returns non-Unicode data, or returns an ordinary reply outside either coordinator."),indent=2))
    with local_experiment():
        fixture=out/"fixtures-replay"
        stage(source,fixture)
        records={}
        for name,query in scenarios.items():
            calls=[dict(jsonrpc="2.0",id=1,**query),dict(jsonrpc="2.0",id=2,method="quit",params={})]
            (out/(name+".requests.json")).write_text(json.dumps(calls,indent=2))
            metric,_=measure(fixture,out/(name+"-supervisor"),[sys.executable,str(Path(__file__).resolve()),"capture",str(out),str(binary),name])
            if metric["exit_code"] or metric["surviving_descendants"]:
                raise RuntimeError(f"Native replay supervisor failed for {name}")
            records[name]=json.loads((out/(name+".wire.json")).read_text())
        assert records["control"]["exit"]==0 and 1 in records["control"]["reply_ids"]
        (out/"results.json").write_text(json.dumps(records,indent=2))


if __name__=="__main__":
    if sys.argv[1]=="capture":
        capture(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    else:
        run(*(Path(s).resolve() for s in sys.argv[1:]))
