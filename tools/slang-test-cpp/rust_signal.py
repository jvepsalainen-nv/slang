"""Compare the saved Rust candidate's actual first/final signals with both measured C++ arms."""
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path


def compare(matrix, suite, out):
    full = suite in ("default","generated")
    stem = f"{suite}-8-"
    rust = matrix / (stem + ("reference" if full else "control") + "-rust")
    cpp = [matrix / (stem + ("r1" if full else "control") + "-" + name) for name in ("stock","prototype")]
    names = {"pass":"passed","fail":"failed","ignored":"ignored","expected-fail":"expected-failure"}
    cases = defaultdict(dict)
    for name,directory in zip(("stock","prototype"),cpp):
        with (directory / "cases.jsonl").open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                cases[row["case"]][name] = dict(first=names.get(row["first"]),final=names.get(row["final"]),
                                                finals=row["final_reports"])
    with (rust / "rust-events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["event"] not in ("attempt","manifest","final"):
                continue
            signals = cases[row["case"]].setdefault("rust",dict(first=None,final=None,finals=0,manifests=0))
            if row["event"] == "manifest":
                signals["manifests"] += 1
            if row["event"] == "attempt" and signals["first"] is None:
                signals["first"] = row["status"]
            if row["event"] == "final":
                signals["finals"] += 1
                signals["final"] = row["status"]
    issues = {name:Counter() for name in ("stock","prototype")}
    counts = Counter()
    out.mkdir(parents=True,exist_ok=True)
    with gzip.open(out/(suite+"-signals.jsonl.gz"),"wt",encoding="utf-8") as stream:
        for case,row in sorted(cases.items()):
            counts.update(row.keys())
            for name in issues:
                cpp_case,rust_case = row.get(name),row.get("rust")
                if not cpp_case or not rust_case:
                    issues[name]["missing-"+("rust" if cpp_case else name)] += 1
                else:
                    for field in ("first","final"):
                        if cpp_case[field] != rust_case[field]:
                            issues[name][field] += 1
                    if rust_case["manifests"] != 1 or rust_case["finals"] != 1 or cpp_case["finals"] != 1:
                        issues[name]["multiplicity"] += 1
            stream.write(json.dumps(dict(case=case,**row))+"\n")
    times = {key:json.loads((directory/"run.json").read_text())["parent_wall_s"]
             for key,directory in zip(("stock","prototype","rust"),[*cpp,rust])}
    return dict(suite=suite,counts=counts,issues=issues,parent_seconds=times)


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("matrix",type=Path)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    rows=[compare(args.matrix,suite,args.out) for suite in ("default","generated","compiler","mixed")]
    (args.out/"summary.json").write_text(json.dumps(rows,indent=2))
