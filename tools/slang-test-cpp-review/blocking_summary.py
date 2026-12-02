"""Collect paired rollout metrics, residual output evidence and the non-overlap check."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
from blocking_matrix import schedule
from blocking_outputs import debug_outputs, exported_dll, module_sdk_paths, single_export_layout
from classify_replay_outputs import classify
from replay_trial_review import read,save
from verify_schedule import ScheduleAudit, console_ids


def audit_resources(arm):
    protocol = read(arm / "protocol.json")
    readings = [
        sample["nvidia"][0]["gpu_busy_percent"]
        for sample in read(arm / "run.workers.json")
        if sample.get("nvidia") and sample["nvidia"][0].get("gpu_busy_percent") is not None
    ]
    result = dict(gpu_busy_samples=len(readings),
                  gpu_busy_median_percent=median(readings) if readings else None,
                  gpu_busy_peak_percent=max(readings, default=None))
    events = arm / "events.jsonl"
    if events.is_file():
        audit = ScheduleAudit(protocol["worker_ceiling"], protocol["gpu_ceiling"])
        with events.open(encoding="utf-8") as stream:
            for line in stream:
                audit.observe(json.loads(line))
        result["schedule"] = audit.finish(console_ids(arm))
    return result


def extra_recordings(arm_paths, roots):
    sessions = [read(arm / "replay-sessions.json") for arm in arm_paths]
    def key(session):
        return session["root"], tuple(sorted(session["fixture_and_sdk_members"].items()))
    counts = [Counter(map(key, rows)) for rows in sessions]
    extra = []
    for i, side in enumerate(("stock", "prototype")):
        for signature, n in (counts[i] - counts[1-i]).items():
            rows = [s for s in sessions[i] if key(s) == signature]
            row = rows[0]
            item = dict(side=side, extra=n, root=row["root"], copies=len(rows),
                        directories=[s["directory"] for s in rows], members=row["fixture_and_sdk_members"])
            if row["root"] == ".slang-replays-test" and row["stream_bytes"] == 10:
                stream = roots[i]/row["root"]/row["directory"]/"stream.bin"
                item["stream_hex"] = stream.read_bytes().hex()
            extra.append(item)
    return extra


def classify_outputs(pair_dir, roots, sdks, producers):
    rows = []
    library_control = pair_dir.parent / "shared-library-control.json"
    if not library_control.is_file():
        library_control = (Path(__file__).resolve().parents[1] / "slang-test-cpp" / "review") / "blocking-default/shared-library-control.json"
    for row in read(pair_dir / "output-triage.json")["rows"]:
        if row["classification"] != "unresolved":
            continue
        path = row["path"]
        try:
            if library_control.is_file() and path in ("tests/library/linked.spirv",
                                                       "tests/library/export-library-generics.slang-module"):
                name = Path(path).name
                references = {label:control["files"][name] for label,control in read(library_control).items()
                              if name in control["files"]}
                if name.endswith(".slang-module"):
                    matches = [[label for label,r in references.items() if probe["exit"] == 0 and
                                probe == r["dump"]] for probe in row["native_dump"][:2]]
                    basis = "successful native module dump"
                else:
                    matches = [[label for label,r in references.items() if r["sha256"] == digest]
                               for digest in row["raw_sha256"][:2]]
                    basis = "complete output bytes"
                if not all(matches):
                    raise ValueError(f"Unmatched stock-control {basis}")
                result = dict(path=path, classification="both match controlled stock library products",
                              basis=basis, matching_controls=matches, raw_sha256=row["raw_sha256"][:2])
            elif path.startswith("tests/ray-tracing-2/") and path.endswith("-cache.slang-module"):
                result = dict(path=path, **module_sdk_paths(path, roots, sdks))
            elif path.startswith("tests/spirv/separate-debug-without-spirv-opt-O0.") and path.endswith(".spv"):
                result = dict(path=path, **debug_outputs(path, roots, sdks))
            elif path == "tests/cpp-compiler/c-compile-pass-through-shared-library.c.actual":
                result = dict(path=path, **exported_dll(path, roots))
            else:
                result = classify(path, roots, producers)
        except (ValueError, AssertionError, UnicodeError, IndexError, OSError) as exc:
            result = dict(path=path, classification="unresolved", raw_sha256=row.get("raw_sha256"),
                          diagnostic=str(exc))
        rows.append(dict(pair=pair_dir.name, **result))
    return rows


def summarize(root,review):
    pairs={}
    intervals=[]
    residual=[]
    producers=read((Path(__file__).resolve().parents[1] / "slang-test-cpp" / "review")/"outputs/default-control/single-writers.json")
    for name in dict.fromkeys(k.rsplit("-",1)[0] for k,_,_,_ in schedule()):
        item=read(review/name/"pair.json")
        arms=item["arms"]
        protocols = [read(root / "arms" / a["arm"] / "protocol.json") for a in arms]
        roots = [Path(p["fixture"]) for p in protocols]
        sdks = [Path(p["command"][0]).parent for p in protocols]
        output_rows = classify_outputs(review / name, roots, sdks, producers)
        residual.extend(output_rows)
        classifications = Counter(r["classification"] for r in output_rows)
        comparisons={}
        for field in ("wall_s","peak_tree_gib","mean_cores","seconds_at_7_6_cores"):
            x,y=[a[field] for a in arms]
            comparisons[field]=dict(stock=x,prototype=y,ratio=y/x if x else None)
        coverage = [a["seconds_at_7_6_cores"] / a["wall_s"] for a in arms]
        comparisons["fraction_at_7_6_cores"] = dict(stock=coverage[0], prototype=coverage[1],
            ratio=coverage[1] / coverage[0] if coverage[0] else None)
        for a in arms:
            r=read(root/"arms"/a["arm"]/"run.json")
            intervals.append(dict(arm=a["arm"],launch_ns=r["launch_utc_ns"],
                                  empty_ns=r["launch_utc_ns"]+round(r["verified_tree_empty_s"]*1e9)))
        resource_audits = [audit_resources(root / "arms" / a["arm"]) for a in arms]
        extra_replays = []
        if any(n != item["matched_replays"] for n in item["replay_counts"]):
            extra_replays = extra_recordings([root / "arms" / a["arm"] for a in arms], roots)
        exports = {}
        for program in item["differing_programs"]:
            try:
                images = [single_export_layout((root / "arms" / a["arm"] / "native-programs" / program).read_bytes())
                          for a in arms]
                exports[program] = dict(images=images, equivalent=images[0]["normalized_sha256"] == images[1]["normalized_sha256"])
            except (OSError, KeyError, ValueError):
                exports[program] = dict(equivalent=False)
        pairs[name]=dict(metrics=comparisons,resources=resource_audits,console=item["case_comparison"],outputs=item["output_triage"],
                         residual=classifications,program_differences=item["differing_programs"], export_layouts=exports,
                         replay_sessions=item["replay_counts"],matched_recordings=item["matched_replays"],
                         extra_recordings=extra_replays)
    intervals.sort(key=lambda i:i["launch_ns"])
    gaps=[(b["launch_ns"]-a["empty_ns"])/1e9 for a,b in zip(intervals,intervals[1:])]
    assert min(gaps)>0
    save(review/"intervals.json",dict(min_gap_s=min(gaps),runs=intervals))
    with gzip.open(review/"residual-evidence.jsonl.gz","wt",encoding="utf-8") as f:
        for row in residual:
            f.write(json.dumps(row)+"\n")
    primary={}
    for suite in ("generated","default"):
        group=[pairs[f"{suite}-8-r{i}"] for i in range(1,6)]
        primary[suite]={}
        for field in ("wall_s","peak_tree_gib","mean_cores","seconds_at_7_6_cores","fraction_at_7_6_cores"):
            rows=[p["metrics"][field] for p in group]
            stats={k:median(r[k] for r in rows) for k in ("stock","prototype")}
            ratios=[r["ratio"] for r in rows if r["ratio"] is not None]
            primary[suite][field]=dict(**stats,ratio_of_medians=stats["prototype"]/stats["stock"] if stats["stock"] else None,
                                       paired_ratios=ratios,median_ratio=median(ratios) if ratios else None)
    timing_limits = {"default": 0.90, "generated": 1.05}
    gates = {}
    for suite, limit in timing_limits.items():
        timings = primary[suite]["wall_s"]
        memory = primary[suite]["peak_tree_gib"]
        gates[suite] = dict(timing_limit=limit, median_time_pass=timings["ratio_of_medians"] <= limit,
                            paired_time_range=[min(timings["paired_ratios"]),max(timings["paired_ratios"])],
                            memory_limit=1.10, largest_paired_memory_ratio=max(memory["paired_ratios"]),
                            all_peak_memory_pass=max(memory["paired_ratios"]) <= 1.10)
    save(review/"rollout.json",dict(primary=primary,performance_gates=gates,pairs=pairs))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("review",type=Path)
    a=p.parse_args()
    summarize(a.root,a.review)
