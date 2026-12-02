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
    times, exits, binaries = {}, {}, {}
    manifest = json.loads((matrix/"matrix.json").read_bytes())
    for name, directory in zip(("stock","prototype","rust"),[*cpp,rust]):
        run = json.loads((directory/"run.json").read_bytes())
        times[name] = run["parent_wall_s"]
        exits[name] = run["exit_code"]
        binaries[name] = json.loads((directory/"protocol.json").read_bytes())["executable_sha256"]
        if binaries[name] != manifest["candidate" if name == "prototype" else name]:
            raise ValueError(f"{directory.name} executable differs from the frozen matrix")
    names = {"pass":"passed","fail":"failed","ignored":"ignored","expected-fail":"expected-failure"}
    cases = defaultdict(dict)
    for name,directory in zip(("stock","prototype"),cpp):
        with (directory / "cases.jsonl").open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if name in cases[row["case"]]:
                    raise ValueError(f"{directory.name} contains duplicate ledger rows for {row['case']}")
                cases[row["case"]][name] = dict(first=names.get(row["first"]),final=names.get(row["final"]),
                                                finals=row["final_reports"])
    cpp_calls, rust_calls = defaultdict(list), defaultdict(list)
    with (cpp[1] / "events.jsonl").open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            if row["event"] == "dispatch":
                cpp_calls[row["case"]].append(row["method"])
    with (rust / "rust-events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["event"] == "dispatch":
                rust_calls[row["case"]].append(row["method"])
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
    changes = {name:{} for name in issues}
    counts = Counter()
    workload = Counter()
    out.mkdir(parents=True,exist_ok=True)
    with gzip.open(out/(suite+"-signals.jsonl.gz"),"wt",encoding="utf-8") as stream:
        for case in sorted(cases.keys() | cpp_calls.keys() | rust_calls.keys()):
            row = cases[case]
            counts.update(row.keys())
            cpp_methods, rust_methods = cpp_calls[case], rust_calls[case]
            workload["prototype_dispatches"] += len(cpp_methods)
            workload["rust_dispatches"] += len(rust_methods)
            if cpp_methods != rust_methods:
                workload["differing_dispatch_sequence_cases"] += 1
            if (cpp_methods and "prototype" not in row) or (rust_methods and "rust" not in row):
                workload["dispatch_without_case_ledger"] += 1
            for name in issues:
                cpp_case,rust_case = row.get(name),row.get("rust")
                if cpp_case is None and rust_case is None:
                    continue
                cpp_final = (cpp_case["final"] or "no final") if cpp_case else "case absent"
                rust_final = (rust_case["final"] or "no final") if rust_case else "case absent"
                if cpp_final != rust_final:
                    bucket = changes[name].setdefault((cpp_final, rust_final),
                        dict(cpp_final=cpp_final, rust_final=rust_final, cases=0, example=case))
                    bucket["cases"] += 1
                if not cpp_case or not rust_case:
                    if not cpp_case:
                        issues[name]["missing-"+name] += 1
                    if not rust_case:
                        issues[name]["missing-rust"] += 1
                else:
                    for field in ("first","final"):
                        if cpp_case[field] is None or rust_case[field] is None or cpp_case[field] != rust_case[field]:
                            issues[name][field] += 1
                    if rust_case["manifests"] != 1 or rust_case["finals"] != 1 or cpp_case["finals"] != 1:
                        issues[name]["multiplicity"] += 1
            stream.write(json.dumps(dict(case=case, **row, prototype_rpc_methods=cpp_methods,
                                         rust_rpc_methods=rust_methods))+"\n")
    transitions = {name:sorted(buckets.values(), key=lambda b:(-b["cases"], b["cpp_final"], b["rust_final"]))
                   for name,buckets in changes.items()}
    return dict(suite=suite,counts=counts,issues=issues,final_transitions=transitions,parent_seconds=times,exit_codes=exits,
                executable_sha256=binaries,rpc_workload=workload)

def write_report(rows, out):
    lines = ["# Saved Rust candidate on eight physical cores", "",
             "All three coordinators used eight worker slots. The full-suite C++ times are from the "
             "preselected first pair. The compiler and mixed controls use their fixed selections. "
             "The elapsed times cover the complete invocation. The saved Rust executable has SHA-256 "
             f"`{rows[0]['executable_sha256']['rust']}`.", "",
             "| Suite | Stock C++ s | C++ prototype s | Saved Rust s | Stock IDs | C++ prototype IDs | Rust IDs | Exit codes, stock / prototype / Rust |",
             "|---|---:|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        t, ids, exits = r["parent_seconds"], r["counts"], r["exit_codes"]
        lines.append(f"| {r['suite']} | {t['stock']:.2f} | {t['prototype']:.2f} | {t['rust']:.2f} | "
                     f"{ids['stock']} | {ids['prototype']} | {ids['rust']} | "
                     f"{exits['stock']} / {exits['prototype']} / {exits['rust']} |")
    lines += ["", "## Outcomes compared with Rust", "",
              "Missing IDs count cases present only on the opposite side. First and final differences "
              "apply to shared IDs and include missing signals. Multiplicity counts shared cases whose "
              "Rust manifest or final count, or C++ final count, differed from one.", "",
              "| Suite | C++ comparison | Missing from C++ | Missing from Rust | Changed first | Changed final | Multiplicity |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for r in rows:
        for name in ("stock","prototype"):
            issues = r["issues"][name]
            lines.append(f"| {r['suite']} | {name} | {issues.get('missing-'+name, 0)} | "
                         f"{issues.get('missing-rust', 0)} | {issues.get('first', 0)} | "
                         f"{issues.get('final', 0)} | {issues.get('multiplicity', 0)} |")
    lines += ["", "## Which final outcomes changed", ""]
    if any(changes for r in rows for changes in r["final_transitions"].values()):
        lines += ["Each row groups case IDs by the final signal reported by the two runners. "
                  "A missing case and an observed case without a final signal are counted separately. "
                  "The example is the first case ID alphabetically in the group.", "",
                  "| Suite | C++ runner | C++ final | Rust final | Cases | Example case |",
                  "|---|---|---|---|---:|---|"]
    else:
        lines.append("Every compared ID had the same final-state label.")
    for r in rows:
        for name, changes in r["final_transitions"].items():
            for change in changes:
                example = change["example"].replace("|", r"\|")
                lines.append(f"| {r['suite']} | {name} | {change['cpp_final']} | {change['rust_final']} | "
                             f"{change['cases']} | `{example}` |")
    lines += ["", "## Native work issued by the two prototypes", "",
              "The event streams identify the RPC method of each dispatch, including replays. "
              "Different per-case method sequences establish a workload difference. Matching method "
              "sequences leave tool arguments and work inside each request unverified. "
              "A whole-run time includes all differing cases, even when a subset of cases agrees.", "",
              "| Suite | C++ dispatches | Rust dispatches | Cases with different dispatch sequences | Cases with dispatches and no corresponding ledger entry | Per-case evidence |",
              "|---|---:|---:|---:|---:|---|"]
    for r in rows:
        w, suite = r["rpc_workload"], r["suite"]
        lines.append(f"| {suite} | {w['prototype_dispatches']} | {w['rust_dispatches']} | "
                     f"{w.get('differing_dispatch_sequence_cases', 0)} | {w.get('dispatch_without_case_ledger', 0)} | "
                     f"[{suite} ledger]({suite}-signals.jsonl.gz) |")
    lines += ["", "The run archives retain the protocols, executable digests, process-tree samples and "
              "raw coordinator events. [Run archives](../arms/index.json) · [Machine-readable comparison](summary.json)"]
    if (out / "mixed-wire/README.md").is_file():
        lines += ["", "A separate functional capture checked native arguments and render outputs for the mixed "
                  "control. [Mixed-control request comparison](mixed-wire/README.md)"]
    (out/"README.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("matrix",type=Path)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    rows=[compare(args.matrix,suite,args.out) for suite in ("default","generated","compiler","mixed")]
    (args.out/"summary.json").write_text(json.dumps(rows,indent=2))
    write_report(rows,args.out)
