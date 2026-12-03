"""Reconcile the observed GPU placements, native work, cases and whole-tree measurements."""

import argparse
import gzip
import json
from pathlib import Path
from statistics import median

from archive_evidence import bundle
from ci_config_review import cases
from gpu_worker_placement import MODES
from replay_trial_review import read, save
from strong_scaling import native_method_sequences


def report(root, dest):
    dest.mkdir(parents=True, exist_ok=True)
    records, checks, archives = {}, {}, []
    for arm in sorted((root / "arms").iterdir()):
        if not (arm / "result.json").exists():
            continue
        records[arm.name] = read(arm / "result.json")
    if len(records) != 18:
        raise ValueError(f"{len(records)} of 18 placements completed")
    intervals = []
    for name in records:
        arm = root / "arms" / name
        run = read(arm / "run.json")
        intervals.append((run["launch_utc_ns"], run["launch_utc_ns"] +
                          round(run["verified_tree_empty_s"] * 1e9), name))
        archives.append(bundle(dest / (name + ".zip"), [
            p for p in arm.rglob("*") if p.is_file() and p.name != "run.activity-live.jsonl"
        ], arm))
    intervals.sort()
    if any(a[1] >= b[0] for a, b in zip(intervals, intervals[1:])):
        raise ValueError("Placement measurement intervals overlap")
    differences = dest / "case-and-method-differences.jsonl.gz"
    with gzip.open(differences, "wt", encoding="utf-8") as file:
        for n in (8, 16):
            reference = root / "arms" / f"{n}s-r1-reference"
            stock = cases(reference / "cases.jsonl")
            for rep in (1, 2):
                floating = native_method_sequences(root / "arms" / f"{n}s-r{rep}-floating")
                for mode in MODES:
                    name = f"{n}s-r{rep}-{mode}"
                    arm = root / "arms" / name
                    actual = cases(arm / "cases.jsonl")
                    diffs = [(k, stock.get(k), actual.get(k)) for k in stock.keys() | actual.keys()
                             if stock.get(k) != actual.get(k)]
                    methods = None
                    if mode != "stock":
                        observed = native_method_sequences(arm)
                        methods = [(k, floating.get(k), observed.get(k))
                                   for k in floating.keys() | observed.keys()
                                   if floating.get(k) != observed.get(k)]
                    for kind, delta in (("vs-frozen-stock", diffs), ("vs-floating-method", methods or [])):
                        for k, expected, result in sorted(delta):
                            file.write(json.dumps(dict(arm=name, kind=kind, case=k,
                                                       reference=expected, observed=result)) + "\n")
                    checks[name] = dict(case_differences=len(diffs),
                                        changed_methods=len(methods) if methods is not None else None)
    save(dest / "results.json", dict(runs=records, checks=checks, archives=archives, intervals=intervals))
    lines = [
        "# Fixed GPU worker placement on eight physical performance cores",
        "",
        "Each pair shows observations in run order. The stock reference uses its frozen renderer. All other "
        "rows use the same instrumented renderer. The peak entry count sums simultaneously observed live "
        "graphics cache entries across traced processes. A process that exits without recording a cache clear "
        "can make that estimate too high. Native device contexts and uncached allocations are outside this metric.",
        "",
        "| Servers | Mode | Wall seconds | Mean CPU cores | Distinct graphics-cache PIDs | Peak graphics entries | Graphics creates | Peak adapter VRAM GiB | Different case histories vs frozen stock |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for n in (8, 16):
        for mode in ("reference", *MODES):
            names = [f"{n}s-r{rep}-{mode}" for rep in ((1,) if mode == "reference" else (1, 2))]
            rows = [records[k] for k in names]
            def pair(f):
                return " / ".join(str(f(r)) for r in rows)
            cells = [
                str(n), mode, pair(lambda r: round(r["wall_s"], 2)), pair(lambda r: round(r["mean_cores"], 2)),
                pair(lambda r: len(r["cache"]["graphics_pids"]) if r["cache"] else "—"),
                pair(lambda r: r["cache"]["peak_graphics_entries"] if r["cache"] else "—"),
                pair(lambda r: r["cache"]["counts"]["graphics_create"] if r["cache"] else "—"),
                pair(lambda r: round(r["vram"]["peak_gib"], 2) if r["vram"]["peak_gib"] is not None else "unavailable"),
                " / ".join(str(checks.get(k, {}).get("case_differences", "reference")) for k in names),
            ]
            lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "## Fixed owners against floating permits", ""]
    for n in (8, 16):
        paired = [[records[f"{n}s-r{rep}-{s}"] for s in ("floating", "fixed")] for rep in (1, 2)]
        relative = [100 * (1 - fixed["wall_s"]/floating["wall_s"]) for floating, fixed in paired]
        lines.append(f"- At {n} servers the two wall-time reductions were {relative[0]:.1f}% and "
                     f"{relative[1]:.1f}%. The median observed reduction was {median(relative):.1f}%.")
        for i, (floating, fixed) in enumerate(paired, 1):
            key = f"{n}s-r{i}-fixed"
            missing_clear = [r["cache"]["counts"].get("uncleared_process_logs", 0) for r in (floating, fixed)]
            lines.append(f"  - Pair {i} used {len(floating['gpu_slots'])} / {len(fixed['gpu_slots'])} "
                         f"slots for device groups and {len(floating['cache']['graphics_pids'])} / "
                         f"{len(fixed['cache']['graphics_pids'])} graphics-cache PIDs. "
                         f"{checks[key]['changed_methods']} cases had different native call sequences. "
                         f"Supervisor faults were {len(floating['faults'])} / {len(fixed['faults'])}. "
                         f"Uncleared cache traces were {missing_clear[0]} / {missing_clear[1]}.")
    lines += ["", "[Design, selection and reproduction](README.md) · [Per-arm cache, cleanup and evidence](results.json) · "
              "[Every differing case or native method sequence](case-and-method-differences.jsonl.gz)", ""]
    (dest / "measurements.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("harness", type=Path)
    args = p.parse_args()
    import sys
    sys.path.insert(0, str(args.harness.resolve()))
    from host_lock import local_experiment
    with local_experiment():
        report(args.root.resolve(), args.dest.resolve())
