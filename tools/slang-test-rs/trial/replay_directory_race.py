"""Replay a native unit's first-attempt failure with shared and isolated working directories."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Barrier, Timer

from host_lock import local_experiment
from parallel_study import measure
from worker_stdout import analyze_wire, frame


CASES=("replayContextMirrorFileCreation","replayContextLoadLatestReplay")
MODES=("sequential-shared","parallel-shared","parallel-isolated")


def unit(name,request_id,params):
    return dict(jsonrpc="2.0",method="unitTest",id=request_id,params=dict(params,testName=name))


def request(binary,cwd,name,params,barrier):
    env=dict(os.environ,PATH=str(binary.parent)+os.pathsep+os.environ.get("PATH",""))
    env.pop("SLANG_RECORD_PATH",None)
    with subprocess.Popen([str(binary),"-parent-pid",str(os.getpid())],cwd=cwd,env=env,
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as worker:
        timeout=Timer(30,worker.kill)
        timeout.start()
        try:
            worker.stdin.write(frame(unit("utf8Decode",1,params)))
            worker.stdin.flush()
            header=worker.stdout.readline()
            assert header.lower().startswith(b"content-length:") and worker.stdout.readline()==b"\r\n",header
            warm=json.loads(worker.stdout.read(int(header.split(b":",1)[1])))
            assert warm["id"]==1 and warm["result"]["returnCode"]==0
            if barrier:barrier.wait(timeout=10)
            quit_call=dict(jsonrpc="2.0",method="quit",id=3,params={})
            timed_out=False
            try:
                stdout,stderr=worker.communicate(frame(unit(name,2,params))+frame(quit_call),timeout=15)
            except subprocess.TimeoutExpired:
                timed_out=True
                worker.kill()
                stdout,stderr=worker.communicate()
            try:
                wire=analyze_wire(stdout)
                replies=[r["result"] for r in wire["replies"] if r["id"]==2]
                reply=replies[0] if len(replies)==1 else None
                unframed=wire["unframed_bytes"]
            except (ValueError, KeyError, TypeError, AttributeError):
                reply=None
                unframed=len(stdout)
            if timed_out: outcome="timeout"
            elif worker.returncode: outcome="abnormal-exit"
            elif unframed or not isinstance(reply,dict) or not isinstance(reply.get("returnCode"),int): outcome="protocol-error"
            elif reply["returnCode"]: outcome="unit-failure"
            else: outcome="passed"
            return dict(pid=worker.pid,exit=worker.returncode,reply=reply,stderr=stderr.decode(errors="replace"),
                        unframed_bytes=unframed,outcome=outcome,stdout_hex=stdout.hex() if outcome!="passed" else None)
        finally:
            timeout.cancel()
            if worker.poll() is None:worker.kill()


def capture(out,binary):
    protocol=json.loads((out/"protocol.json").read_text())
    params=protocol["unit_params"]
    results=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for rep in range(protocol["repetitions"]):
            for mode in MODES[rep%3:]+MODES[:rep%3]:
                base=out/"fixtures-replay"/str(rep)/mode
                dirs=[base/(case if mode=="parallel-isolated" else "shared") for case in CASES]
                for directory in set(dirs):directory.mkdir(parents=True)
                barrier=Barrier(2) if mode.startswith("parallel") else None
                if barrier:
                    pending=[pool.submit(request,binary,directory,case,params,barrier) for directory,case in zip(dirs,CASES)]
                    responses=[job.result() for job in pending]
                else:
                    responses=[request(binary,directory,case,params,None) for directory,case in zip(dirs,CASES)]
                results.append(dict(repetition=rep,mode=mode,responses=dict(zip(CASES,responses)),
                                    streams=[str(p.relative_to(base)) for p in base.rglob("stream.bin")]))
    (out/"observations.json").write_text(json.dumps(results,indent=2))


def run(root,binary):
    source=root/"repeat-windows-full-1/C-events.jsonl"
    out=root/"replay-directory-race"
    out.mkdir(exist_ok=False)
    active={}
    original=[]
    attempts=[]
    for r in map(json.loads,source.open(encoding="utf-8")):
        if r["event"]=="dispatch":
            active[r["pid"]]=r
            if r["params"].get("testName")==CASES[1]:
                original.append(dict(request=r,active_cases=[v["case"] for v in active.values()]))
        elif r["event"]=="rpc":
            active.pop(r["pid"],None)
        elif r["event"]=="attempt" and r["case"].endswith("/"+CASES[1]+".internal"):
            attempts.append(r)
    assert [r["status"] for r in attempts]==["failed","passed"]
    assert any(v.endswith("/"+CASES[0]+".internal") for v in original[0]["active_cases"])
    protocol=dict(binary=str(binary),sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                  repetitions=12,unit_params=original[0]["request"]["params"],source=str(source),
                  observed_dispatches=original,observed_attempts=attempts,modes=MODES,
                  expectation="Both native units should pass in isolated directories and in sequence. Check whether failures recur when both use .slang-replays-test in the same working directory concurrently.")
    (out/"protocol.json").write_text(json.dumps(protocol,indent=2))
    with local_experiment():
        metric,_=measure(out,out/"supervisor",[sys.executable,str(Path(__file__).resolve()),"capture",str(out),str(binary)])
        if metric["exit_code"] or metric["surviving_descendants"]:raise RuntimeError("Native replay supervisor failed")
        observed=json.loads((out/"observations.json").read_text())
        summary={mode:{case:sum(r["responses"][case]["outcome"]!="passed" for r in observed if r["mode"]==mode)
                       for case in CASES} for mode in MODES}
        outcomes={mode:{case:dict(Counter(r["responses"][case]["outcome"] for r in observed if r["mode"]==mode))
                        for case in CASES} for mode in MODES}
        (out/"summary.json").write_text(json.dumps(dict(repetitions=12,failures=summary,outcomes=outcomes),indent=2))


if __name__=="__main__":
    if sys.argv[1]=="capture":capture(Path(sys.argv[2]),Path(sys.argv[3]))
    else:run(*(Path(s).resolve() for s in sys.argv[1:]))
