"""Audit rollout matrix pairs, including whole fixtures, native replay members and emitted programs."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from archive_evidence import bundle, digest
from blocking_matrix import capture_programs, schedule
from layout_literal import compare as pointer_compare
from replay_trial_review import inspect_arm, read, save
from results import compare_console_signals
from source_read_review import normalize_sdk_path
from triage_outputs import analyze
from verify_measurements import executable_products


def wait_for(path):
    while not path.exists():
        time.sleep(2)


def audit_pair(key, root, dest, tracked, known, historic, products, physical_cores=8):
    from output_audit import normalized,retained_files
    pair = dest/key
    pair.mkdir(exist_ok=True,parents=True)
    suite,slots,rep = key.split("-")
    arms=[root/(key+"-"+side) for side in ("stock","prototype")]
    protocols=[read(arm/"protocol.json") for arm in arms]
    fixtures=[Path(p["fixture"]) for p in protocols]
    sides=[]
    session_counts=[]
    rows=[]
    for arm,p,fixture in zip(arms,protocols,fixtures):
        assert p["physical_cores"]==physical_cores and p["worker_ceiling"]==p["gpu_ceiling"]==int(slots)
        assert p["mask"]==protocols[0]["mask"]==read(arm/"run.json")["job_affinity_mask"]
        r=inspect_arm(arm,known,{})
        sessions=read(arm/"replay-sessions.json")
        normalize_sdk_path(p,fixture,sessions)
        save(arm/"replay-sessions.json",sessions)
        session_counts.append(Counter((s["root"],tuple(sorted(s["fixture_and_sdk_members"].items()))) for s in sessions))
        sides.append(retained_files(fixture,".",tracked))
        with gzip.open(arm/"fixture-changes.jsonl.gz","wt",encoding="utf-8") as f:
            for path,entry in sorted(sides[-1].items()):
                f.write(json.dumps(dict(path=path,**entry))+"\n")
        files=[arm/n for n in ("protocol.json","run.json","run.log","run.activity.json","run.workers.json",
               "cases.jsonl","cases-summary.json","replay-sessions.json","events.jsonl","fixture-changes.jsonl.gz",
               "programs.json") if (arm/n).is_file()]
        r["archive"]=bundle(dest/(arm.name+".zip"),files,arm)
        rows.append(r)
    assert rows[0]["dll_sha256"]==rows[1]["dll_sha256"]
    libs=[p["runtime_binaries"] for p in protocols]
    sdk_diffs=sorted(k for k in set().union(*libs) if libs[0].get(k)!=libs[1].get(k))
    assert set(sdk_diffs)<=set(products)|{"test-server.exe","slang-test-cpp.exe"},sdk_diffs
    with gzip.open(pair/"case-differences.jsonl.gz","wt",encoding="utf-8") as diffs:
        cases=compare_console_signals(*arms,diffs)
    counts, differences=Counter(),[]
    for name in sorted(sides[0].keys()|sides[1].keys()):
        if name.split("/")[0] in (".slang-replays",".slang-replays-test",".slang-replays-fs-test"):
            continue
        a,b=[s.get(name) for s in sides]
        tag="different"
        if a==b:
            tag="identical"
        elif a and b and a["change"]==b["change"] and a["change"]!="absent" and max(a["bytes"],b["bytes"])<=16*1024**2:
            x=normalized(fixtures[0]/name,fixtures[0])
            if x is not None and x==normalized(fixtures[1]/name,fixtures[1]):
                tag="equivalent text"
            elif name.endswith("/embed-downstream-ir-spirv.slang-module"):
                parsed=pointer_compare([f/name for f in fixtures])
                if parsed[0]["sha256_with_pointer_zeroed"]==parsed[1]["sha256_with_pointer_zeroed"]:
                    tag="equivalent declaration pointer"
        if tag=="different":
            differences.append(dict(path=name,left=a,right=b))
        counts[tag]+=1
    save(pair/"summary.json",dict(differences=differences))
    triage=root.parent/"triage"/key
    triage.mkdir(parents=True,exist_ok=True)
    analyze(SimpleNamespace(left=arms[0],right=arms[1],repeat=historic/f"matched-{suite}-8-stock",
                            audit=pair,out=triage))
    detail=read(triage/"summary.json")
    save(pair/"output-triage.json",detail)
    programs=[read(arm/"programs.json") for arm in arms]
    executable_differences=[f for f in set().union(*programs) if
                            programs[0].get(f,{}).get("normalized_sha256")!=programs[1].get(f,{}).get("normalized_sha256")]
    item=dict(arms=rows,case_comparison=cases,tracked=len(tracked),retained_counts=counts,
              output_triage=detail["counts"],emitted_program_counts=[len(s) for s in programs],
              differing_programs=sorted(executable_differences),sdk_differences=sdk_diffs,
              replay_counts=[s.total() for s in session_counts],
              matched_replays=(session_counts[0]&session_counts[1]).total())
    save(pair/"pair.json",item)
    print(key,cases["differences"],item["output_triage"],item["differing_programs"],flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("root","out","repo","harness","historic"):
        p.add_argument("--"+key,required=True,type=lambda s:Path(s).resolve())
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from output_audit import staged_blobs
    known=read((Path(__file__).resolve().parents[1] / "slang-test-cpp" / "review")/"outputs/generated-fixture/primary-replay-matches.json")["examples"]
    known={(v["stream.bin"],v["index.bin"]):k for k,v in known.items()}
    tracked=products=None
    for key,suite,slots,side in schedule():
        arm=args.root/"arms"/key
        wait_for(arm/"protocol.json")
        with local_experiment():
            if not (arm/"run.json").is_file():
                raise RuntimeError(f"No completed measurement in {arm}")
            if products is None:
                products=executable_products(args.repo)
            if not (arm/"programs.json").exists():
                capture_programs(arm,products)
            other=key.rsplit("-",1)[0]+("-stock" if side=="prototype" else "-prototype")
            pair=key.rsplit("-",1)[0]
            if (args.out/pair/"pair.json").is_file() or not (args.root/"arms"/other/"programs.json").exists():
                continue
            if tracked is None:
                tracked=staged_blobs(args.repo,read(arm/"protocol.json")["revision"],".")
                tracked={k:v for k,v in tracked.items() if not k.startswith("external/") and k!="external"}
            audit_pair(pair,args.root/"arms",args.out,tracked,known,args.historic,products)


if __name__=="__main__":
    main()
