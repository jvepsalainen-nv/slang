"""Verify exact case ownership when a frozen Rust worker dies inside a four-case batch."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import random
import sys

from host_lock import local_experiment
from parallel_study import measure


def verify(root,native,candidate):
    out=root/"bounded-worker-faults"
    out.mkdir(exist_ok=True)
    if any(out.iterdir()):raise ValueError(f"Expected an empty evidence directory at {out}")
    scenarios=[("clean",37,None,False),("transient",37,3,False),("same-order",37,3,False),
               ("different-order",92,3,False),("bad-result-on-replay",37,3,True),("repeated",37,1,False)]
    plan=dict(scenarios=scenarios,workers=1,batch_size=4,outer_retries=False,
              candidate_sha256=hashlib.sha256(candidate.read_bytes()).hexdigest(),
              expectations="Each of six file IDs has one manifest, first attempt, and final. Request three loses only its current case and replays that case on request one of a different worker. A wrong compiler-output check still fails after a successful replay. Repeated request-one loss fails each case after two transports. All workers stop and no descendants survive.")
    (out/"protocol.json").write_text(json.dumps(plan,indent=2))
    result={}
    with local_experiment():
        for label,seed,ordinal,bad in scenarios:
            fixture=out/("fixtures-"+label)
            cases=fixture/"faults"
            cases.mkdir(parents=True)
            logical=list(range(6))
            random.Random(seed).shuffle(logical)
            ids=[]
            for position,number in enumerate(logical):
                name=f"{position}-case{number}.slang"
                ids.append("faults/"+name)
                marker=f"owned_result_{number}"
                want="absent_result_marker" if bad and position==2 else marker
                shader=(f"//TEST:SIMPLE(filecheck=OUT):-target spirv-asm -entry main -stage compute\n"
                        f"#warning {marker}\n[numthreads(1,1,1)] void main(){{}}\n\n\n\n//OUT: {want}\n")
                (cases/name).write_text(shader)
            env=os.environ.copy()
            for hook in ("DIE","GARBLE","KILL"):
                env.pop(f"SLANG_TEST_SERVER_{hook}_ON_REQUEST",None)
            if ordinal:env["SLANG_TEST_SERVER_DIE_ON_REQUEST"]=str(ordinal)
            events=out/(label+"-events.jsonl")
            command=[str(candidate),"-test-dir","faults","-use-test-server","-server-count","1","-api","cpu",
                     "-disable-retries","--batch-size","4","--bin-dir",str(native),"--events",str(events),"faults/"]
            metric,_=measure(fixture,out/label,command,events,env=env)
            rows=list(map(json.loads,events.read_text().splitlines()))
            event=lambda kind:[r for r in rows if r["event"]==kind]
            for kind in ("manifest","attempt","final"):
                assert Counter(r["case"] for r in event(kind))==Counter(ids),(label,kind)
            assert all(r["attempt"]==1 for r in event("attempt")),label
            starts=Counter(r["pid"] for r in event("worker_start"))
            assert starts==Counter(r["pid"] for r in event("worker_stop")),label
            finals={r["case"]:r for r in event("final")}
            observed=[]
            for pos,key in enumerate(ids):
                calls=[r for r in event("rpc") if r["case"]==key]
                retried=ordinal==1 or (ordinal==3 and pos==2)
                assert [r["transport"] for r in calls]==([1,2] if retried else [1]),(label,key)
                assert [bool(r["error"]) for r in calls]==([True,ordinal==1] if retried else [False]),(label,key)
                if retried:
                    assert calls[0]["ordinal"]==ordinal and calls[1]["ordinal"]==1 and calls[0]["pid"]!=calls[1]["pid"]
                    observed.append(key)
                failed=ordinal==1 or (bad and pos==2)
                assert finals[key]["status"]==("failed" if failed else "passed"),(label,key)
                if bad and pos==2:assert "FileCheck" in finals[key]["reason"]
            assert [r["case"] for r in event("dispatch")]==[key for key in ids for _ in range(2 if key in observed else 1)]
            assert metric["exit_code"]==int(ordinal==1 or bad) and metric["surviving_descendants"]==0,label
            if ordinal!=1:assert any(r["reason"]=="batch boundary" for r in event("worker_stop")),label
            result[label]=dict(seed=seed,ids=ids,transport_replays=observed,workers=sum(starts.values()),
                               final={k:r["status"] for k,r in finals.items()},exit=metric["exit_code"])
        assert result["transient"]==result["same-order"]
        assert result["transient"]["transport_replays"]!=result["different-order"]["transport_replays"]
        (out/"summary.json").write_text(json.dumps(result,indent=2))


if __name__=="__main__":
    verify(*(Path(s).resolve() for s in sys.argv[1:]))
