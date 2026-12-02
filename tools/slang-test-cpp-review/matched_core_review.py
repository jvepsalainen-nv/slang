"""Summarize paired full-suite runs when the physical-core allocation follows the server cap."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from blocking_outputs import single_export_layout
from blocking_summary import audit_resources, classify_outputs, extra_recordings
from profile_run import cpu_bins
from replay_trial_review import read, save


def summarize(root, review, fixed, fixed_review):
    producers = read((Path(__file__).resolve().parents[1] / "slang-test-cpp" / "review") / "outputs/default-control/single-writers.json")
    matrix = read(root / "matrix.json")
    rows = []
    intervals = []
    residuals = []
    all_differences = []
    for suite in ("generated", "default"):
        for n in (1, 2, 4, 8, 16):
            key = f"{suite}-{n}-r1"
            arm_root = (fixed if n == 8 else root) / "arms"
            pair_dir = (fixed_review if n == 8 else review) / key
            pair = read(pair_dir / "pair.json")
            paths = [arm_root / a["arm"] for a in pair["arms"]]
            protocols = [read(p / "protocol.json") for p in paths]
            fixtures = [Path(p["fixture"]) for p in protocols]
            sdks = [Path(p["command"][0]).parent for p in protocols]
            metrics = []
            for path, arm, protocol in zip(paths, pair["arms"], protocols):
                run = read(path / "run.json")
                cpus = matrix["logical_cpus"][str(n)]
                mask = hex(sum(1 << logical for logical in cpus))
                assert protocol["selected_logical"] == cpus and protocol["mask"] == mask == run["job_affinity_mask"]
                assert protocol["worker_ceiling"] == protocol["gpu_ceiling"] == protocol["physical_cores"] == n
                assert arm["remaining_after_cleanup"] == 0
                bins = cpu_bins(read(path/"run.activity.json"), run)
                saturated = sum(b["seconds"] for b in bins if b["cores"] >= 0.95 * n)
                metrics.append(dict(arm=path.name, seconds=arm["wall_s"], mean_cores=arm["mean_cores"],
                                    utilization=arm["mean_cores"]/n, peak_tree_gib=arm["peak_tree_gib"],
                                    at_95pct_s=saturated, at_95pct_fraction=saturated/arm["wall_s"],
                                    cases=arm["cases"], exit=arm["exit"], remaining=arm["remaining_after_cleanup"],
                                    survivors_at_grace=arm["survivors_at_grace"],
                                    worker_faults=Counter(e["event"] for e in arm["faults"]),
                                    replay_damage=len(arm["known_corruption"]), replay_structure_issues=len(arm["structural_findings"]),
                                    resources=audit_resources(path)))
                launch = run["launch_utc_ns"]
                intervals.append(dict(arm=path.name, source="fixed" if n==8 else "matched", launch_ns=launch,
                                      empty_ns=launch+round(run["verified_tree_empty_s"]*1e9)))
            with gzip.open(pair_dir/"case-differences.jsonl.gz","rt",encoding="utf-8") as f:
                all_differences.extend(dict(pair=key,**json.loads(line)) for line in f)
            details = classify_outputs(pair_dir, fixtures, sdks, producers)
            residuals.extend(details)
            programs = {}
            for name in pair["differing_programs"]:
                try:
                    layouts = [single_export_layout((p/"native-programs"/name).read_bytes()) for p in paths]
                    programs[name] = dict(layouts=layouts, equivalent=layouts[0]["normalized_sha256"]==layouts[1]["normalized_sha256"])
                except (KeyError, OSError, ValueError):
                    programs[name] = dict(equivalent=False)
            rows.append(dict(suite=suite, cores=n, servers=n, readings=metrics, ratio=metrics[1]["seconds"]/metrics[0]["seconds"],
                             cases=pair["case_comparison"], matched_replays=pair["matched_replays"], replay_counts=pair["replay_counts"],
                             extra_replays=extra_recordings(paths,fixtures) if min(pair["replay_counts"]) != max(pair["replay_counts"]) or
                             pair["matched_replays"] != min(pair["replay_counts"]) else [],
                             original_output_triage=pair["output_triage"], program_counts=pair["emitted_program_counts"],
                             program_metadata=programs, classified_outputs=Counter(r["classification"] for r in details)))
    # Eight-on-eight is one shared measurement. Also check the new timing
    # intervals against every other repetition in the fixed-allocation trial.
    fixed_runs = read(fixed_review/"intervals.json")["runs"]
    intervals = [r for r in intervals if r["source"] == "matched"]
    intervals.extend(dict(source="fixed", **r) for r in fixed_runs)
    intervals.sort(key=lambda i:i["launch_ns"])
    gap = min((b["launch_ns"]-a["empty_ns"])/1e9 for a,b in zip(intervals,intervals[1:]))
    assert gap > 0
    save(review/"results.json",rows)
    save(review/"intervals.json",dict(min_gap_s=gap,runs=intervals))
    save(review/"case-differences.json",all_differences)
    save(review/"matrix.json",matrix)
    with gzip.open(review/"residual-evidence.jsonl.gz","wt",encoding="utf-8") as f:
        for row in residuals:
            f.write(json.dumps(row)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","review","fixed","fixed_review"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    summarize(args.root,args.review,args.fixed,args.fixed_review)
