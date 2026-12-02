"""Bundle the physical scaling and native server comparisons with logs and raw measurements."""
import argparse
import gzip
import json
from pathlib import Path
import shutil
import sys
from archive_evidence import bundle
from results import compare_console_signals

BASE_FILES = ("run.json","run.log","run.activity.json","run.workers.json","protocol.json",
              "cases.jsonl","cases-summary.json","differences.json","differences.jsonl")


def physical_report(source, progress, signals):
    lines = ["# One-core and sixteen-core scaling controls", "",
             "Each pair ran once on the same physical allocation with one native server per allocated core. "
             "Both CPU allocation and worker count change between the one-core and sixteen-core measurements. "
             "The separate four-, eight- and sixteen-server comparisons hold the allocation at eight performance cores. "
             "[Machine-readable results](progress.json) · [Run archives](index.json)", "",
             "| Suite | Physical cores | Runner | Parent s | Mean cores | Allocation used | Seconds at ≥95% | Peak tree GiB |",
             "|---|---:|---|---:|---:|---:|---:|---:|"]
    outcomes = []
    allocations = {}
    for pair in progress:
        suite, cores = pair["suite"], pair["cores"]
        details = []
        for runner in ("stock", "prototype"):
            directory = source / f"{suite}-{cores}-{runner}"
            protocol = json.loads((directory / "protocol.json").read_bytes())
            verdicts = json.loads((directory / "cases-summary.json").read_bytes())
            run = json.loads((directory / "run.json").read_bytes())
            counts = {cpu["logical"]:cpu["efficiency"] for cpu in protocol["topology"] if cpu["group"] == 0}
            allocation = tuple((n, counts[n]) for n in protocol["selected_logical"])
            if allocations.setdefault(cores, allocation) != allocation:
                raise ValueError(f"Different CPU allocation at {cores} cores")
            r = pair["runs"][runner]
            details.append((verdicts["unique"], r["exit"], r["surviving_descendants"],
                            run["remaining_after_cleanup"], verdicts["missing_final"] + verdicts["repeated_final"]))
            lines.append(f"| {suite} | {cores} | {runner} | {r['seconds']:.2f} | {r['mean_cores']:.2f} | "
                         f"{r['mean_percent']:.1f}% | {r['seconds_above_95_percent']:.1f} | {r['peak_GiB']:.2f} |")
        counts = signals[f"{suite}-{cores}"]["differences"]
        differences = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"
        paired_fields = " | ".join(f"{a} / {b}" for a, b in zip(details[0], details[1]))
        outcomes.append(f"| {suite} | {cores} | {paired_fields} | {differences} |")
    lines += ["", "## Physical allocation", ""]
    for cores, allocation in sorted(allocations.items()):
        by_class = {}
        for logical, efficiency in allocation:
            by_class.setdefault(efficiency, []).append(str(logical))
        groups = [f"class {level} on logical CPU{'s' if len(cpus) > 1 else ''} {', '.join(cpus)}"
                  for level, cpus in sorted(by_class.items())]
        lines.append(f"- {cores} physical core{'s' if cores != 1 else ''} used " + " and ".join(groups) + ".")
    lines += ["", "The mean divides Windows Job Object CPU time by parent wall time. Time at 95% uses "
              "five-second samples and the allocation of that row. Peak memory is job-wide commit.", "",
              "## Correctness and cleanup", "",
              "Paired entries list stock first and prototype second. A survivor is a descendant still alive "
              "after the supervisor's grace period. The last process count is taken after external cleanup. "
              "Difference counts include missing cases, changed first or final verdicts, changed sequences of "
              "reported attempts, and final report counts other than one. A case can have multiple differences. "
              "[Per-pair counts](console-signals.json) · [Per-case differences](console-differences.jsonl.gz)", "",
              "| Suite | Cores | Case IDs | Exit codes | Survivors at grace | Remaining after cleanup | "
              "Missing or repeated finals | Difference counts |",
              "|---|---:|---|---|---|---|---|---|"]
    lines.extend(outcomes)
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind",choices=("physical","server"))
    for name in ("source","out","harness"):
        parser.add_argument(name,type=lambda s:Path(s).resolve())
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        plan=json.loads((args.source/"experiment.json").read_text())
        progress=json.loads((args.source/"progress.json").read_text())
        if args.kind=="server":
            keys=[a["key"] for a in plan["arms"]]
            assert {a["key"] for a in progress}==set(keys)
        else:
            if sorted((r["suite"], r["cores"]) for r in progress) != sorted(map(tuple, plan["schedule"])):
                raise ValueError("Incomplete physical-core comparison")
            keys=[f"{suite}-{cores}-{runner}" for suite,cores in plan["schedule"] for runner in ("stock","prototype")]
            signals = {}
            with gzip.open(args.out/"console-differences.jsonl.gz", "wt", encoding="utf-8") as diffs:
                for suite, cores in plan["schedule"]:
                    key = f"{suite}-{cores}"
                    signals[key] = compare_console_signals(args.source/(key+"-stock"), args.source/(key+"-prototype"), diffs)
            (args.out/"console-signals.json").write_text(json.dumps(signals, indent=2)+"\n")
            (args.out/"README.md").write_text(physical_report(args.source, progress, signals), encoding="utf-8")
        index=[]
        for key in keys:
            directory=args.source/key
            if args.kind=="server":
                files=[directory/name for name in BASE_FILES if (directory/name).exists()]
                files.extend((args.source/"server-events"/key).glob("*.tsv"))
            else:
                files = [directory/name for name in BASE_FILES if not name.startswith("differences.")]
                if key.endswith("-prototype"):
                    files.extend(directory/name for name in ("differences.json", "differences.jsonl", "events.jsonl"))
                for path in files:
                    if not path.is_file():
                        raise FileNotFoundError(path)
            index.append(bundle(args.out/(key+".zip"),files,args.source))
        for name in ("experiment.json","progress.json"):
            shutil.copyfile(args.source/name,args.out/name)
        (args.out/"index.json").write_text(json.dumps(index,indent=2))


if __name__=="__main__":
    main()
