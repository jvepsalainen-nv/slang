"""Summarize every frozen arm and its predeclared paired decision metrics."""
import json
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def report(root, out):
    manifest = read(root / "matrix.json")
    rows = {}
    for arm in manifest["arms"]:
        key = arm["key"]
        directory = root / key
        metric = read(directory / "run.json")
        protocol = read(directory / "protocol.json")
        assert metric["remaining_after_cleanup"] == 0 and not metric.get("supervisor_intervention")
        assert metric["job_affinity_mask"] == protocol["mask"] and len(protocol["selected_logical"]) == 8
        assert protocol["worker_ceiling"] == arm["slots"] == protocol["gpu_ceiling"]
        profile = read(directory / "profile.json") if (directory / "profile.json").is_file() else {}
        cpu = metric["tree_kernel_cpu_s"] + metric["tree_user_cpu_s"]
        row = dict(key=key, suite=arm["suite"], runner=arm["name"], slots=arm["slots"],
                   parent_s=metric["parent_wall_s"], tree_empty_s=metric["verified_tree_empty_s"],
                   peak_GiB=metric["peak_job_commit_bytes"]/2**30, cores=cpu/metric["parent_wall_s"],
                   threshold_s=profile.get("seconds_at_95pct_of_eight"),
                   threshold_percent=100*profile.get("seconds_at_95pct_of_eight",0)/metric["parent_wall_s"] if profile else None,
                   observed_s=profile.get("observed_s"), exit=metric["exit_code"],
                   survivors_at_grace=[p["name"] for p in metric["survivors"]["sampled"]],
                   affinity=protocol["mask"], retries=protocol["retries"])
        for file in ("cases-summary", "differences", "parity"):
            if (directory / (file+".json")).is_file():
                values = read(directory / (file+".json"))
                row[file] = {k:v for k,v in values.items() if k not in ("transport_faults","discovery_errors")}
        rows[key] = row
    out.mkdir(parents=True, exist_ok=True)
    (out / "arm-metrics.json").write_text(json.dumps(list(rows.values()), indent=2))
    lines = ["# Paired workstation results", "",
             "Elapsed time is measured to coordinator exit. Peak memory is Windows Job Object peak commit across the complete tree. The time to a verified empty tree includes the supervisor’s grace period when a descendant survives. Every primary arm used eight workers, affinity mask 0xc03c03 and normal Release retries.", "",
             "| Suite | Pair | Stock seconds | Prototype seconds | Time ratio | Stock GiB | Prototype GiB | Memory ratio | Case or verdict differences |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    summary = {}
    for suite in ("default", "generated"):
        times, peaks, stock, trial = [], [], [], []
        for rep in range(1,6):
            a,b = [rows[f"{suite}-8-r{rep}-{runner}"] for runner in ("stock","prototype")]
            ratio, memory = b["parent_s"]/a["parent_s"], b["peak_GiB"]/a["peak_GiB"]
            times.append(ratio)
            peaks.append(memory)
            stock.append(a)
            trial.append(b)
            diff_file = root / b["key"] / "differences.jsonl"
            diff = sum(1 for _ in diff_file.open(encoding="utf-8"))
            lines.append(f"| {suite} | {rep} | {a['parent_s']:.2f} | {b['parent_s']:.2f} | {ratio:.4f} | "
                         f"{a['peak_GiB']:.2f} | {b['peak_GiB']:.2f} | {memory:.4f} | {diff} |")
        summary[suite] = dict(median_paired_ratio=median(times), paired_range=[min(times),max(times)],
                              ratio_of_medians=median(r["parent_s"] for r in trial)/median(r["parent_s"] for r in stock),
                              median_stock_s=median(r["parent_s"] for r in stock), median_prototype_s=median(r["parent_s"] for r in trial),
                              median_peak_ratio=median(peaks), max_pair_peak_ratio=max(peaks),
                              max_peak_ratio=max(r["peak_GiB"] for r in trial)/max(r["peak_GiB"] for r in stock))
    (out / "primary-metrics.json").write_text(json.dumps(summary, indent=2))
    lines += ["", "| Suite | Median stock s | Median prototype s | Median paired ratio (range) | Ratio of median times | Worst paired memory ratio |",
              "|---|---:|---:|---:|---:|---:|"]
    for suite, s in summary.items():
        low, high=s["paired_range"]
        lines.append(f"| {suite} | {s['median_stock_s']:.2f} | {s['median_prototype_s']:.2f} | "
                     f"{s['median_paired_ratio']:.4f} ({low:.4f}–{high:.4f}) | {s['ratio_of_medians']:.4f} | "
                     f"{s['max_pair_peak_ratio']:.4f} |")
    lines += ["", "## Utilization and cleanup across all arms", "",
              "The 7.6-core threshold uses time-weighted five-second means. A partial final bin uses its observed width. Fractions use the entire parent wall time. A dash indicates an arm without a computed CPU occupancy series. The Rust rows retain absolute timing and the outcome differences in their parity ledgers.", "",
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
    lines += ["", "## Instrumentation control", "",
              "The compiler-only control disables retries and uses the frozen selection. Each stock comparison toggles external sampling. Each prototype comparison toggles both external sampling and its per-event ledger. Times include process startup.", "",
              "| Runner | Instrumented / uninstrumented paired time ratios | Median ratio |",
              "|---|---|---:|"]
    for name in ("stock", "prototype"):
        ratios = [rows[f"compiler-8-overhead{i}-on-{name}"]["parent_s"]/rows[f"compiler-8-overhead{i}-off-{name}"]["parent_s"] for i in range(1,4)]
        lines.append(f"| {name} | {', '.join(f'{r:.4f}' for r in ratios)} | {median(ratios):.4f} |")
    (out / "measurements.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paired", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    report(args.paired, args.out)
