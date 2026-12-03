"""Summarize paired Windows CI runs and list every discrepancy relevant to promotion."""

import argparse
import json
from pathlib import Path


def report(path):
    results = json.loads((path / "local-results.json").read_bytes())
    old = json.loads((path / "previous-stock-differences.json").read_bytes())
    arms = results["arms"]
    lines = [
        "# Corrected Windows CI selections against stock",
        "",
        "Each pair ran once on the same physical cores with the same compiler, native unit DLLs, filters "
        "and retry settings. The GPU row includes a separate invocation of the required T4-only selection. "
        "The local GPU was an RTX 4090. Runtime sums both invocations, and memory is the larger peak. "
        "Stock is the reference for case histories and outputs.",
        "",
        "| Selection | Servers / cores | Stock s | Prototype s | Time reduction | Stock / prototype cores used | Stock / prototype peak tree GiB |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    evidence = []
    issues = []
    for pair in results["comparisons"]:
        a, b = pair["left"], pair["right"]
        if not (a.endswith("-stock") and b.endswith("-prototype")):
            continue
        left, right = arms[a], arms[b]
        config, tier, cores, servers, _ = b.split("-")
        name = config.capitalize() + " " + ("CPU" if tier == "nogpu" else "GPU selection")

        def skipped_file_retries(part):
            stock = left["passes"][part]["file_retry"]
            candidate = right["passes"][part]["file_retry"]
            return (
                config == "debug"
                and any(16 < n <= 100 for n in stock["console_retried"])
                and 16 < candidate["deferred_files"] <= 100
                and not candidate["second_attempt_rpc_cases"]
            )

        saving = f"{pair['reduction_percent']:.1f}%"
        if any(skipped_file_retries(part) for part in pair["parts"]):
            saving = "Different retry workload"
        lines.append(
            f"| {name} | {servers[:-1]} / {cores[:-1]} | {left['wall_s']:.2f} | {right['wall_s']:.2f} | "
            f"{saving} | {left['mean_cores']:.2f} / {right['mean_cores']:.2f} | "
            f"{left['peak_commit_gib']:.2f} / {right['peak_commit_gib']:.2f} |"
        )
        rc = pair["replay_counts"]
        matched = pair["matched_replays"]
        if rc != [matched, matched] or left["recording_issues"] or right["recording_issues"]:
            issues.append(
                f"{name}, {servers[:-1]} servers: {matched} matching replay sessions, totals {rc}."
            )
        for part, p in pair["parts"].items():
            lhs, rhs = left["passes"][part], right["passes"][part]
            row = rhs["cases"]
            baseline_retries, candidate_retries = lhs["file_retry"], rhs["file_retry"]
            if skipped_file_retries(part):
                issues.append(
                    f"{b}/{part} stock entered the deferred file retry loop for {baseline_retries['console_retried'][0]} failures. "
                    f"The independent candidate deferred {candidate_retries['deferred_files']} files, exceeded its fixed threshold of 16, "
                    "and dispatched zero second-attempt file RPCs. The wall times cover different work."
                )
            products = p["programs"]
            differences = p["differences"]
            output_issues = [v["name"] for v in products["changed"] if not v["equivalent"]]
            if output_issues:
                issues.append(
                    f"{b}/{part} has different program outputs: {', '.join(output_issues)}."
                )
            if differences:
                issues.append(f"{b}/{part} case history differences: {differences}.")
            if rhs["faults"] or rhs["schedule"]["errors"] or rhs["transport_replays"]:
                issues.append(
                    f"{b}/{part} supervisor or schedule findings: {rhs['faults']}, {rhs['schedule']['errors']}, {rhs['transport_replays']} transport replays."
                )
            if row["missing_final"] or row["repeated_final"] or lhs["exit"] != rhs["exit"]:
                issues.append(
                    f"{b}/{part} has a missing or repeated final report or different exit."
                )
            if any(x["remaining"] or x["supervisor"] for x in (lhs, rhs)):
                issues.append(f"{b}/{part} did not complete normal process-tree cleanup.")
            label = name + (", required follow-up" if part != "primary" else "")
            evidence.append(
                f"| {label} | {servers[:-1]} | {row['unique']:,} | {row['final_counts'].get('fail', 0)} | "
                f"{lhs['exit']} / {rhs['exit']} | {matched} / {rc[0]} / {rc[1]} | "
                f"{len(output_issues)} | {lhs['survivors_at_grace']['processes']} / {rhs['survivors_at_grace']['processes']} |"
            )
    lines += [
        "",
        "## Correctness, products and cleanup",
        "",
        "Replay counts cover the final suite fixture. Each matching session includes every normalized member "
        "and its multiplicity. For the two-part GPU job this inventory is shared. The program column counts "
        "unexplained differences after the PE output audit. Every case history includes attempts, final "
        "verdict and final-report count. The grace column counts surviving process-tree members before "
        "the harness cleans up.",
        "",
        "| Selection | Servers | Prototype cases | Failed | Stock / prototype exit | Matched / stock / prototype recordings | Different products | Stock / prototype survivors at grace |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *evidence,
        "",
        "## Comparison to the previous stock SDK",
        "",
    ]
    for name, changes in sorted(old.items()):
        lines.append(f"- {name} had {len(changes)} changed case histories.")
    lines += [
        "",
        "[Every changed case against historical stock](previous-stock-differences.json)",
        "",
        "## Findings from the same-cap pairs",
        "",
    ]
    lines.extend(
        ["- " + issue for issue in issues]
        or [
            "All paired case histories, exit statuses, required product comparisons and replay multisets matched. "
            "Every prototype schedule audit reconciled. The native supervisor recorded zero transport or shutdown "
            "faults, and every measured process tree was empty after cleanup."
        ]
    )
    if issues or any(old.values()):
        decision = (
            "**Keep stock as the production gate.** The detailed findings below identify the "
            "case, product, process or previous-stock comparisons that need review before promotion."
        )
    else:
        decision = (
            "**Use the corrected build for a non-gating Windows x64 comparison and keep stock authoritative.** "
            "The local correctness checks support that step. This trial has a single timing pair per configuration, "
            "uses four or eight workstation performance cores, and uses an RTX 4090 for the T4 selection. "
            "Hosted T4 and ARM64 production adoption needs evidence on those machines. The broader five-pair "
            "full-suite performance comparison predates these fixes."
        )
    lines[2:2] = [
        decision,
        "",
        "The independent candidate timed here also uses 16 as its deferred file-retry threshold in Debug. "
        "Stock allows up to 100. Case parity on a particular CI selection cannot validate the intermediate range. "
        "The stock integration uses the same native constant for both paths and exercises the boundary with 17 deliberately failing files. "
        "[Stock-port design and controls](../stock-ports/README.md)",
        "",
    ]
    lines += [
        "",
        "[Pair comparisons, schedule audits and supervisor signals](local-results.json) · "
        "[Measured intervals](local-intervals.json) · [Per-case differences](case-differences.jsonl.gz)",
        "",
        "## Utilization",
        "",
        "[Worker occupancy, in-flight RPCs, CPU and runtime bounds](corrected-scheduling/README.md)",
        "",
        "![Stock and prototype CPU use in the Release CPU selection](release-cpu-utilization.png)",
        "",
        "![Stock and prototype CPU use in the Debug CPU selection](debug-cpu-utilization.png)",
    ]
    (path / "ci-results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(report(parser.parse_args().directory)))
