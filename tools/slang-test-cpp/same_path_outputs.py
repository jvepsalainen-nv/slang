"""Reproduce differing retained files with fresh fixtures at identical paths and co-located binaries."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import sys
from ledger import ledger


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("repo","runtime","analysis","audit","out","harness"):
        p.add_argument(name,type=lambda s:Path(s).resolve())
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from stage import stage
    from trial_sampler import measure
    with local_experiment():
        directory=Path(tempfile.mkdtemp(prefix="cpp-path-control-")).resolve()
        fixture=directory/"suite"
        names=[r["path"] for r in json.loads((args.audit/"summary.json").read_text())["differences"]]
        owners=json.loads((args.analysis/"dependencies.json").read_text())["output_owners"]
        import gzip
        with gzip.open(args.analysis/"group-waits.jsonl.gz","rt",encoding="utf-8") as stream:
            groups={json.loads(s)["group"] for s in stream}
        select=set()
        provenance={}
        for name in names:
            sources=owners.get(name.lower(),[])
            if not sources:
                sources=[g for g in groups if name.startswith(g+".")]
            if not sources:
                sources=[g for g in groups if Path(g).parent==Path(name).parent]
            assert sources,name
            select.update(sources)
            provenance[name]=sources
        selection=args.out/"files.txt"
        selection.write_text("\n".join(sorted(select))+"\n",encoding="utf-8")
        mask=sum(1<<n for n in performance_cores(8)[1])
        for env in list(os.environ):
            if env.startswith(("SLANG_CPP_","SLANG_FAULT_","SLANG_TEST_SERVER_TRACE_","SLANG_TEST_SERVER_WAKE_")):
                del os.environ[env]
        os.environ["SLANG_TEST_RPC_TIMEOUT_MS"]="120000"
        rows=[]
        for index,name in enumerate(("stock","prototype","stock")):
            arm=args.out/f"{index}-{name}"
            arm.mkdir()
            stage(args.repo,fixture)
            cli=[str(args.runtime/("slang-test.exe" if name=="stock" else "slang-test-cpp.exe")),
                 "-use-test-server","-server-count","8","-include-list",str(selection)]
            if name=="prototype":
                # Keep the scored coordinator's same history and resource behavior.
                cli+=["--cpp-schedule","history","--cpp-history",str(args.audit.parent/"resources-default-8/history.json"),
                      "--cpp-events",str(arm/"events.jsonl")]
            measure(fixture,arm/"run",cli,affinity=mask)
            ledger(arm)
            metric=json.loads((arm/"run.json").read_text())
            assert metric["remaining_after_cleanup"]==0 and not metric.get("supervisor_intervention")
            hashes={}
            for path in names:
                f=fixture/path
                hashes[path]=hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None
            rows.append(dict(arm=name,command=cli,fixture=str(fixture),hashes=hashes,exit=metric["exit_code"]))
            retired=directory/f"retired-{index}"
            if fixture.resolve().parent!=directory or retired.resolve().parent!=directory or retired.exists():
                raise RuntimeError("unexpected private scratch path")
            fixture.rename(retired)
        counts={}
        comparisons=[]
        for path in names:
            a,b,c=(r["hashes"][path] for r in rows)
            status=("missing-in-control" if not all((a,b,c)) else "all-identical" if a==b==c else
                    "matches-one-stock" if b in (a,c) else "different-from-both-stock")
            counts[status]=counts.get(status,0)+1
            comparisons.append(dict(path=path,status=status,stock_first=a,prototype=b,stock_second=c,
                                    stock_varies=a!=c))
        (args.out/"summary.json").write_text(json.dumps(dict(scratch=str(directory),selected=len(select),counts=counts,
            output_sources=provenance,paths=comparisons,arms=rows),indent=2))


if __name__=="__main__":
    main()
