"""Produce phase models, cohort ledgers, native time attribution and artifact inventories."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys
from dependency_inventory import inventory
from phase_model import model
from trace_analysis import analyze, trace_rows


def cohort(matrix, directory, out):
    names=set()
    for e in trace_rows(directory/"events.jsonl"):
        if (e["event"] == "manifest" and not e["retry"] and e["group"].startswith("tests/")
                and e["group"] < "tests/neural/"):
            names.add(e["case"])
    stock = {r["case"]:r for r in trace_rows(matrix/"default-8-r1-stock/cases.jsonl")}
    stock_names = {case for case in stock if case.startswith("tests/") and case < "tests/neural/"}
    candidate = {r["case"]:r for r in trace_rows(directory/"cases.jsonl")}
    issues=Counter()
    with gzip.open(out/"pre-neural-cases.jsonl.gz","wt",encoding="utf-8") as stream:
        for case in sorted(names | stock_names):
            a,b = stock.get(case), candidate.get(case)
            if case not in names:
                issues["missing_from_policy_cohort"] += 1
            if case not in stock_names:
                issues["absent_from_stock_cohort"] += 1
            if not a or not b:
                issues["missing"] += 1
            else:
                for key in ("first","final","final_reports"):
                    if a[key]!=b[key]:
                        issues[key]+=1
            stream.write(json.dumps(dict(case=case,stock=a,prototype=b,policy_manifest=case in names))+"\n")
    (out/"pre-neural-summary.json").write_text(json.dumps(dict(cases=len(names),issues=issues,
        stock_cases=len(stock_names),
        stock_case_id_sha256=hashlib.sha256("\n".join(sorted(stock_names)).encode()).hexdigest(),
        case_id_sha256=hashlib.sha256("\n".join(sorted(names)).encode()).hexdigest()),indent=2))


def review(directory, repo, out):
    out.mkdir(parents=True,exist_ok=True)
    analyze(directory,out)
    model(directory,out/"phase-model.json")
    inventory(directory,repo,out/"dependencies.json")
    if json.loads((directory/"protocol.json").read_text())["suite"]=="default":
        cohort(directory.parent,directory,out)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("directory","repo","out","harness"):
        parser.add_argument(name,type=lambda p:Path(p).resolve())
    args=parser.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        review(args.directory,args.repo,args.out)
