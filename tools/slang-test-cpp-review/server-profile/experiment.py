"""Run a separate frozen, eight-core test-server experiment with both C++ coordinators."""
import argparse
from itertools import groupby
import hashlib
import json
from pathlib import Path
import sys


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source","harness","runtime","calibration","selection","out"):
        p.add_argument("--"+name,type=lambda s:Path(s).resolve(),required=True)
    args=p.parse_args()
    here=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(here))
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from measure import run_arm
    from ledger import ledger,compare
    args.out.mkdir(parents=True,exist_ok=True)
    arms=[]
    # Both coordinators use both settings on full suites. Smaller alternating
    # repetitions estimate response to the idle-read policy with fresh servers.
    for suite in ("generated","compiler","mixed","default"):
        repeats=3 if suite in ("compiler","mixed") else 1
        for rep in range(1,repeats+1):
            order=[("stock","poll"),("prototype","wake"),("stock","wake"),("prototype","poll")]
            if (suite in ("compiler","default")) ^ (rep%2==0):
                order.reverse()
            for runner,mode in order:
                arms.append(dict(key=f"{suite}-r{rep}-{runner}-{mode}",suite=suite,rep=rep,runner=runner,mode=mode))
    bin=args.runtime/"Release/bin"
    metadata=json.loads((args.runtime/"build.json").read_text())
    assert metadata["wake_variant"]
    assert hashlib.sha256((bin/"test-server.exe").read_bytes()).hexdigest()==metadata["profile_sha256"]
    manifest=dict(build=metadata,affinity="8 physical performance cores",workers=8,arms=arms)
    protocol=args.out/"experiment.json"
    if protocol.exists():
        if json.loads(protocol.read_text())!=manifest:raise ValueError("experiment inputs changed")
    else:
        protocol.write_text(json.dumps(manifest,indent=2))
    done=[]
    for _, cohort in groupby(arms, key=lambda a: (a["suite"], a["rep"])):
        with local_experiment():
            for arm in cohort:
                key=arm["key"]
                dest=args.out/key
                if not (dest/"run.json").is_file():
                    sidecar=args.out/"server-events"/key
                    sidecar.mkdir(parents=True,exist_ok=False)
                    cli=["--source",str(args.source),"--harness",str(args.harness),
                         "--bin",str(bin),"--workers","8","--out",str(dest),"--suite",arm["suite"]]
                    if arm["runner"]=="prototype":
                        cli+=["--runner",str(bin/"slang-test-cpp.exe")]
                        if arm["suite"] in ("default","generated"):
                            cli+=["--order","history","--history",str(args.calibration/f"resources-{arm['suite']}-8/history.json")]
                        else:
                            cli+=["--order","resources"]
                    if arm["suite"]=="compiler":
                        cli+=["--compiler-files",str(args.selection)]
                    print("Starting",key,flush=True)
                    env=dict(SLANG_TEST_SERVER_TRACE_DIR=str(sidecar),
                             SLANG_TEST_SERVER_WAKE_INPUT="1" if arm["mode"]=="wake" else "0")
                    run_arm(cli, env)
                with local_experiment():
                    metric=json.loads((dest/"run.json").read_text())
                    assert metric["remaining_after_cleanup"]==0 and not metric.get("supervisor_intervention")
                    logs=list((args.out/"server-events"/key).glob("*.tsv"))
                    if not logs:raise ValueError(f"No server events for {key}")
                    ledger(dest)
                    done.append(dict(key=key,parent_s=metric["parent_wall_s"],exit=metric["exit_code"],server_logs=len(logs)))
                    (args.out/"progress.json").write_text(json.dumps(done,indent=2))
                    print("Finished",key,round(metric["parent_wall_s"],2),flush=True)


if __name__=="__main__":
    main()
