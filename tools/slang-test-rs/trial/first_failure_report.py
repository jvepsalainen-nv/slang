"""Reconcile candidate-only first failures with their attempt reasons, RPCs and final results."""
from collections import Counter
import json
from pathlib import Path


def report(root):
    observations=[]
    counts=[]
    for folder in sorted(root.glob("repeat-*")):
        if not folder.is_dir() or not (folder/"inputs.json").is_file():continue
        for arm in "BC":
            ledger=folder/f"parity-{arm}.jsonl"
            if not (folder/f"parity-{arm}.json").is_file():continue
            cases={}
            with ledger.open(encoding="utf-8") as stream:
                for r in map(json.loads,stream):
                    if r["native_first"] is None or r["native_first"]=="failed" or r["rust_attempts"][:1]!=["failed"]:
                        continue
                    cases[r["case"]]=dict(run=folder.name,arm=arm,case=r["case"],native_first=r["native_first"],
                                          native_final=r["native"],rust_final=r["rust"],rust_attempts=r["rust_attempts"],
                                          first_reason=None,first_rpc_errors=[])
            if cases:
                with (folder/(arm+"-events.jsonl")).open(encoding="utf-8") as stream:
                    for event in map(json.loads,stream):
                        case=cases.get(event.get("case"))
                        if case is None or case["first_reason"] is not None:continue
                        if event["event"]=="attempt" and event["attempt"]==1:
                            case["first_reason"]=event["reason"]
                        elif event["event"] in ("rpc","transport_failure") and event.get("error"):
                            case["first_rpc_errors"].append({k:event.get(k) for k in ("error","pid","ordinal","previous","worker_exit")})
                assert all(case["first_reason"] is not None for case in cases.values())
            observations.extend(cases.values())
            counts.append((folder.name,arm,len(cases),sum(r["rust_final"]==["passed"] for r in cases.values()),
                           sum(bool(r["first_rpc_errors"]) for r in cases.values())))
    if not counts:return False
    with (root/"candidate-first-failures.jsonl").open("w",encoding="utf-8") as dest:
        for row in observations:dest.write(json.dumps(row)+"\n")
    lines=["# Candidate-only first failures in the local repetitions","",
           "Each row counts shared IDs whose first Rust attempt failed and whose first C++ outcome was a pass, skip or expected failure. The detailed ledger includes the first failure message and any worker error before that attempt finished. Gaps and missing IDs are counted in the separate parity reports.","",
           "| Run | Arm | Candidate-only first failures | Later passed | Had a worker error on that attempt |",
           "|---|---|---:|---:|---:|"]
    lines.extend("| "+" | ".join(map(str,row))+" |" for row in counts)
    recovered=Counter(r["case"] for r in observations if r["rust_final"]==["passed"])
    if recovered:
        lines+=["","| Case that passed on retry | Occurrences |","|---|---:|"]
        lines.extend(f"| {k} | {n} |" for k,n in recovered.most_common())
    if (root/"replay-directory-race/protocol.json").is_file():
        lines+=["","In the first bounded Windows full run, replayContextLoadLatestReplay failed its initial recording-path assertion. Its dispatch overlapped replayContextMirrorFileCreation in a different worker. Both native units use .slang-replays-test under the same working directory. LoadLatestReplay passed on its second attempt. [Dispatch overlap and native assertions](replay-directory-race/protocol.json)"]
    if (root/"replay-directory-race/summary.json").is_file():
        experiment=json.loads((root/"replay-directory-race/summary.json").read_text())
        lines+=["",f"The direct native reproduction ran each condition {experiment['repetitions']} times with fresh workers. [Native replies and recorded files](replay-directory-race/observations.json)","",
                "| Native unit execution | MirrorFileCreation failures | LoadLatestReplay failures |","|---|---:|---:|"]
        for name,results in experiment["failures"].items():
            lines.append(f"| {name} | {results['replayContextMirrorFileCreation']} | {results['replayContextLoadLatestReplay']} |")
        for mode, cases in experiment["outcomes"].items():
            for case, outcomes in cases.items():
                detail=", ".join(f"{n} {key}" for key,n in sorted(outcomes.items()) if key!="passed")
                if detail:
                    lines.append(f"\nIn {mode}, {case} produced {detail}.")
    lines+=["","[Per-case first-attempt reasons and worker errors](candidate-first-failures.jsonl) · [Full timing and verdict counts](paired-full-suites.md)"]
    (root/"candidate-first-failures.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return True
