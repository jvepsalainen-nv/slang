"""Summarize every frozen arm and its predeclared paired decision metrics."""
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
from profile_run import cpu_bins


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def compare_console_signals(stock_dir, candidate_dir, differences, baseline_ids=None, fixed_cohort=None):
    def cases(directory):
        with (directory / "cases.jsonl").open(encoding="utf-8") as stream:
            rows = {}
            for record in map(json.loads, stream):
                case = record["case"]
                if case in rows:
                    raise ValueError(f"{directory.name} has two ledger rows for {case}")
                rows[case] = record
            return rows

    stock, candidate = cases(stock_dir), cases(candidate_dir)
    counts = Counter()
    cohort_differences = Counter()
    for case in sorted(stock.keys() | candidate.keys()):
        before, after = stock.get(case), candidate.get(case)
        if before is None or after is None:
            reasons = ["missing_stock" if before is None else "missing_candidate"]
        else:
            reasons = [field for field in ("first", "final", "reports") if before[field] != after[field]]
            if before["final_reports"] != 1 or after["final_reports"] != 1:
                reasons.append("final_multiplicity")
        if reasons:
            counts.update(reasons)
            counts["cases"] += 1
            if fixed_cohort is not None and case in fixed_cohort:
                cohort_differences.update(reasons)
                cohort_differences["cases"] += 1
            differences.write(json.dumps(dict(stock_arm=stock_dir.name, candidate_arm=candidate_dir.name,
                                               case=case, reasons=reasons, stock=before, candidate=after)) + "\n")
    result = dict(stock_ids=len(stock), candidate_ids=len(candidate), differences=dict(counts))
    if fixed_cohort is not None:
        result["fixed_cohort"] = dict(expected=len(fixed_cohort), stock_present=len(fixed_cohort & stock.keys()),
                                      candidate_present=len(fixed_cohort & candidate.keys()),
                                      differences=dict(cohort_differences))
    if baseline_ids is not None:
        result["baseline_id_differences"] = {
            "stock_missing": sorted(baseline_ids - stock.keys()),
            "stock_extra": sorted(stock.keys() - baseline_ids),
            "candidate_missing": sorted(baseline_ids - candidate.keys()),
            "candidate_extra": sorted(candidate.keys() - baseline_ids),
        }
    return result


def instrumentation_table(root, out, rows):
    lines = ["", "## Instrumentation control", "",
              "The compiler-only control disables retries and uses the frozen selection. Each stock comparison toggles external sampling. Each prototype comparison toggles both external sampling and its per-event ledger. Times include process startup.", "",
              "| Runner | Pair | Sampling off s | Sampling on s | Time ratio | IDs off / on | Differing cases | Exit off / on |",
              "|---|---:|---:|---:|---:|---|---:|---|"]
    with gzip.open(out / "instrumentation-differences.jsonl.gz", "wt", encoding="utf-8") as diffs:
        for name in ("stock", "prototype"):
            matched_ratios = []
            for rep in range(1, 4):
                off, on = [rows[f"compiler-8-overhead{rep}-{mode}-{name}"] for mode in ("off", "on")]
                pair = compare_console_signals(root / off["key"], root / on["key"], diffs)
                ratio = on["parent_s"] / off["parent_s"]
                changed = pair["differences"].get("cases", 0)
                if pair["stock_ids"] > 0 and not changed and off["exit"] == on["exit"]:
                    matched_ratios.append(ratio)
                lines.append(f"| {name} | {rep} | {off['parent_s']:.2f} | {on['parent_s']:.2f} | "
                             f"{ratio:.4f} | {pair['stock_ids']} / {pair['candidate_ids']} | {changed} | "
                             f"{off['exit']} / {on['exit']} |")
            if matched_ratios:
                lines.append(f"| {name} | Matched median (n={len(matched_ratios)}) | | | "
                             f"{median(matched_ratios):.4f} | | | |")
    lines += ["", "The median includes pairs with identical selected cases, reported attempts, final verdicts "
              "and exit codes. In the case ledger, the reference arm has sampling off and the comparison arm "
              "has it on. [Per-case instrumentation differences](instrumentation-differences.jsonl.gz)"]
    return lines


def report(root, out):
    manifest = read(root / "matrix.json")
    reference = read(root / manifest["arms"][0]["key"] / "protocol.json")
    rows = {}
    for arm in manifest["arms"]:
        key = arm["key"]
        directory = root / key
        metric = read(directory / "run.json")
        protocol = read(directory / "protocol.json")
        assert metric["remaining_after_cleanup"] == 0 and not metric.get("supervisor_intervention")
        assert metric["job_affinity_mask"] == protocol["mask"] == reference["mask"]
        assert protocol["host"] == reference["host"]
        assert sum(1 << n for n in protocol["selected_logical"]) == int(protocol["mask"], 16)
        assert len(set(protocol["selected_logical"])) == 8
        assert protocol["worker_ceiling"] == arm["slots"] == protocol["gpu_ceiling"]
        activity = read(directory / "run.activity.json")
        bins = cpu_bins(activity, metric)
        observed_s = sum(b["seconds"] for b in bins)
        high_s = sum(b["seconds"] for b in bins if b["cores"] >= 7.6)
        cpu = metric["tree_kernel_cpu_s"] + metric["tree_user_cpu_s"]
        row = dict(key=key, suite=arm["suite"], runner=arm["name"], slots=arm["slots"],
                   parent_s=metric["parent_wall_s"], tree_empty_s=metric["verified_tree_empty_s"],
                   peak_GiB=metric["peak_job_commit_bytes"]/2**30, cores=cpu/metric["parent_wall_s"],
                   tree_cpu_s=cpu, tree_user_cpu_s=metric["tree_user_cpu_s"],
                   tree_kernel_cpu_s=metric["tree_kernel_cpu_s"], coordinator_cpu_s=metric.get("parent_cpu_s"),
                   threshold_s=high_s if bins else None,
                   threshold_percent=100*high_s/metric["parent_wall_s"] if bins else None,
                   observed_s=observed_s if bins else None,
                   sampled_mean_cores=activity[-1]["tree_cpu_s"]/observed_s if bins else None,
                   unsampled_tail_s=metric["parent_wall_s"]-observed_s if bins else None,
                   exit=metric["exit_code"],
                   survivors_at_grace=[p["name"] for p in metric["survivors"]["sampled"]],
                   affinity=protocol["mask"], retries=protocol["retries"], cache=protocol["cache"])
        for file in ("cases-summary", "differences", "parity"):
            if (directory / (file+".json")).is_file():
                values = read(directory / (file+".json"))
                row[file] = {k:v for k,v in values.items() if k not in ("transport_faults","discovery_errors")}
        rows[key] = row
    out.mkdir(parents=True, exist_ok=True)
    baselines = {}
    for suite in ("default", "generated"):
        ledger = Path(__file__).resolve().parents[1] / "slang-test-cpp/review/baseline" / suite / "cases.jsonl.gz"
        with gzip.open(ledger, "rt", encoding="utf-8") as stream:
            ids = [r["case"] for r in map(json.loads, stream)]
        if not ids or len(ids) != len(set(ids)):
            raise ValueError(f"Incomplete or duplicated baseline case inventory in {ledger}")
        baselines[suite] = set(ids)
    pre_neural = {name for name in baselines["default"] if name.startswith("tests/") and name < "tests/neural/"}
    signals = {}
    with gzip.open(out / "paired-console-differences.jsonl.gz", "wt", encoding="utf-8") as stream:
        for key, row in rows.items():
            if row["runner"] != "prototype":
                continue
            stock_key = key.removesuffix("-prototype") + "-stock"
            if key.endswith(("-compatible-prototype", "-resources-prototype")):
                # The two additional scheduling policies use the preselected first stock repetition.
                stock_key = f"{row['suite']}-8-r1-stock"
            signals[key] = compare_console_signals(
                root / stock_key, root / key, stream, baselines.get(row["suite"]),
                pre_neural if row["suite"] == "default" else None)
            signals[key]["stock_arm"] = stock_key
    (out / "paired-console-signals.json").write_text(json.dumps(signals, indent=2))
    (out / "arm-metrics.json").write_text(json.dumps(list(rows.values()), indent=2))
    lines = ["# Paired workstation results", "",
             f"Elapsed time is measured to coordinator exit. Peak memory is Windows Job Object peak commit across the complete tree. The time to a verified empty tree includes the supervisor’s grace period when a descendant survives. Every primary arm used eight workers, affinity mask {reference['mask']} and normal Release retries.", "",
             "| Suite | Pair | Stock seconds | Prototype seconds | Time ratio | Stock GiB | Prototype GiB | Memory ratio | Differing IDs | Changed first | Changed final |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    summary = {}
    for suite in ("default", "generated"):
        times, peaks, stock, trial = [], [], [], []
        matched_repetitions = []
        for rep in range(1,6):
            a,b = [rows[f"{suite}-8-r{rep}-{runner}"] for runner in ("stock","prototype")]
            ratio, memory = b["parent_s"]/a["parent_s"], b["peak_GiB"]/a["peak_GiB"]
            times.append(ratio)
            peaks.append(memory)
            stock.append(a)
            trial.append(b)
            diff = signals[b["key"]]["differences"]
            selection = signals[b["key"]]["baseline_id_differences"]
            if not any(selection.values()) and not diff and a["exit"] == b["exit"]:
                matched_repetitions.append(rep)
            lines.append(f"| {suite} | {rep} | {a['parent_s']:.2f} | {b['parent_s']:.2f} | {ratio:.4f} | "
                         f"{a['peak_GiB']:.2f} | {b['peak_GiB']:.2f} | {memory:.4f} | "
                         f"{diff.get('cases', 0)} | {diff.get('first', 0)} | {diff.get('final', 0)} |")
        summary[suite] = dict(median_paired_ratio=median(times), paired_range=[min(times),max(times)],
                              ratio_of_medians=median(r["parent_s"] for r in trial)/median(r["parent_s"] for r in stock),
                              median_stock_s=median(r["parent_s"] for r in stock), median_prototype_s=median(r["parent_s"] for r in trial),
                              median_peak_ratio=median(peaks), max_pair_peak_ratio=max(peaks),
                              max_peak_ratio=max(r["peak_GiB"] for r in trial)/max(r["peak_GiB"] for r in stock))
        timing_limit = reference["default_median_target" if suite == "default" else "generated_median_ceiling"]
        memory_limit = reference["peak_tree_ceiling"]
        summary[suite].update(
            time_ratio_limit=timing_limit, median_time_within_limit=summary[suite]["ratio_of_medians"] <= timing_limit,
            peak_memory_ratio_limit=memory_limit, all_pairs_within_memory_limit=max(peaks) <= memory_limit,
            pre_tuning_stock_case_count=len(baselines[suite]), matched_console_and_exit_repetitions=matched_repetitions,
        )
    (out / "primary-metrics.json").write_text(json.dumps(summary, indent=2))
    lines += ["", "Differing IDs counts cases with a missing ID, a changed sequence of reported outcomes, "
              "or a final report count other than one. The first and final columns count changed verdicts among shared IDs. "
              "The ledgers retain the full sequence visible on the native console, including pending-retry reports. "
              "[Counts for every C++ comparison](paired-console-signals.json) · "
              "[Per-case discrepancies](paired-console-differences.jsonl.gz)", "",
              "| Suite | Median stock s | Median prototype s | Median paired ratio (range) | Ratio of median times | Worst paired memory ratio |",
              "|---|---:|---:|---:|---:|---:|"]
    for suite, s in summary.items():
        low, high=s["paired_range"]
        lines.append(f"| {suite} | {s['median_stock_s']:.2f} | {s['median_prototype_s']:.2f} | "
                     f"{s['median_paired_ratio']:.4f} ({low:.4f}–{high:.4f}) | {s['ratio_of_medians']:.4f} | "
                     f"{s['max_pair_peak_ratio']:.4f} |")
    lines += ["", "The timing check uses the ratio of the two five-run medians. The memory check applies the "
              "growth ceiling to each pair. The last column lists repetitions in which both runners selected the "
              "pre-tuning stock inventory, reported the same sequence of case outcomes, and returned the same process exit code. "
              "Required outputs, native diagnostics and worker recovery have separate evidence.", "",
              "| Suite | Median time within limit | Every paired peak within limit | Repetitions with matching console outcomes and exit |",
              "|---|---|---|---|"]
    for suite, s in summary.items():
        matched = ", ".join(map(str, s["matched_console_and_exit_repetitions"])) or "none"
        timing = "yes" if s["median_time_within_limit"] else "no"
        memory = "yes" if s["all_pairs_within_memory_limit"] else "no"
        lines.append(f"| {suite} | {timing} (≤{s['time_ratio_limit']:.2f}) | "
                     f"{memory} (≤{s['peak_memory_ratio_limit']:.2f}) | {matched} |")
    lines += ["", "## Fresh private cache controls", "",
              "Each runner started once per suite with empty private temporary, CUDA, OpenGL and XDG "
              "cache directories. The OS file cache was uncontrolled. The warm columns give the five-run "
              "primary medians for context. A single private-cache pair per suite cannot isolate the cost "
              "of warming any one cache.", "",
              "| Suite | Warm stock median s | Warm prototype median s | Private stock s | Private prototype s | "
              "Private stock / prototype peak GiB | Private pair differing cases | Private pair changed finals |",
              "|---|---:|---:|---:|---:|---|---:|---:|"]
    for suite, warm in summary.items():
        stock, prototype = [rows[f"{suite}-8-cold-{runner}"] for runner in ("stock", "prototype")]
        diff = signals[prototype["key"]]["differences"]
        lines.append(f"| {suite} | {warm['median_stock_s']:.2f} | {warm['median_prototype_s']:.2f} | "
                     f"{stock['parent_s']:.2f} | {prototype['parent_s']:.2f} | "
                     f"{stock['peak_GiB']:.2f} / {prototype['peak_GiB']:.2f} | "
                     f"{diff.get('cases', 0)} | {diff.get('final', 0)} |")
    lines += ["", "## Fixed pre-neural outcomes across default-suite comparisons", "",
              f"The pre-tuning stock ledger defines these {len(pre_neural):,} case IDs. Their paths start with "
              "`tests/` and sort before `tests/neural/`. The columns count reported cases, including skips. "
              "Changing execution order preserves membership. Each row uses its paired stock run, except the "
              "two supplemental scheduling policies, which use the first eight-worker stock run.", "",
              "| Prototype arm | Stock IDs present | Prototype IDs present | Differing cases | Changed first | Changed final |",
              "|---|---:|---:|---:|---:|---:|"]
    for key, pair in signals.items():
        if "fixed_cohort" in pair:
            cohort = pair["fixed_cohort"]
            diff = cohort["differences"]
            lines.append(f"| {key} | {cohort['stock_present']} | {cohort['candidate_present']} | "
                         f"{diff.get('cases', 0)} | {diff.get('first', 0)} | {diff.get('final', 0)} |")
    lines += ["", "## Utilization and cleanup across all arms", "",
              "The mean-core column divides job CPU seconds by parent wall time. Windows reads final job accounting after allowing descendants up to 15 seconds to exit, so it can include CPU consumed after the parent exits. The 7.6-core threshold uses time-weighted five-second means from samples taken while the parent ran. A partial final bin uses its observed width. Fractions use the entire parent wall time. The machine-readable table also records the sampled mean and the interval from the last sample to parent exit. A dash identifies a run with sampling disabled. The Rust rows retain absolute measurements and the outcome differences in their parity ledgers.", "",
              "| Arm | Parent s | Mean cores | Seconds ≥7.6 | Wall % ≥7.6 | Peak GiB | Tree empty s | Surviving processes before forced cleanup |",
              "|---|---:|---:|---:|---:|---:|---:|---|"]
    for key, r in rows.items():
        threshold = "— | —" if r["threshold_s"] is None else f"{r['threshold_s']:.1f} | {r['threshold_percent']:.1f}"
        survivors = ", ".join(r["survivors_at_grace"]) or "none"
        lines.append(f"| {key} | {r['parent_s']:.2f} | {r['cores']:.2f} | {threshold} | "
                     f"{r['peak_GiB']:.2f} | {r['tree_empty_s']:.2f} | {survivors} |")
    lines += ["", "## Rust outcome equivalence", "", "| Suite | Stock IDs | Rust IDs | Issue counts |",
              "|---|---:|---:|---|"]
    for key, r in rows.items():
        if r["runner"] != "rust":
            continue
        p = r["parity"]
        detail = ", ".join(f"{k} {v}" for k,v in p["issues"].items()) or "none"
        lines.append(f"| {r['suite']} | {p['native_final_ids']} | {p['rust_final_ids']} | {detail} |")
    lines.extend(instrumentation_table(root, out, rows))
    (out / "measurements.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paired", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    report(args.paired, args.out)
