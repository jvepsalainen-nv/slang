"""Compare adjacent stock-port configurations in the counterbalanced generated-suite runs."""

import argparse
from collections import Counter
from io import StringIO
import json
from pathlib import Path
import sys

from replay_trial_review import read, save
from stock_port_build import BASE
from stock_port_core_review import stock_rpc_diagnostics
from stock_port_review import (
    MODES,
    compare,
    metrics,
    verify_binary_roles,
    workload_args,
)
from strong_scaling import native_method_sequences


def report(root, corrected, dest):
    modes = MODES["Release", "generated"]
    arms = {}
    steps = []
    intervals = []
    selection = [
        "-use-test-server",
        "-server-count",
        "8",
        "-test-dir",
        "docs/generated/tests",
        "-expected-failure-list",
        "docs/generated/tests/_meta/expected-failures.txt",
    ]
    cpu_mask = None
    for rep in (1, 2):
        order = modes if rep == 1 else tuple(reversed(modes))
        paths = {m: root / "arms" / f"release-generated-{m}-r{rep}" for m in modes}
        for mode in order:
            path = paths[mode]
            run = read(path / "run.json")
            protocol = read(path / "protocol.json")
            verify_binary_roles(root, corrected, protocol, "Release", mode)
            if cpu_mask is None:
                cpu_mask = protocol["mask"]
            if (
                workload_args(protocol) != selection
                or protocol["revision"] != BASE
                or protocol["mask"] != cpu_mask
            ):
                raise ValueError(
                    f"Different selection, fixture revision or CPU set at {path}"
                )
            if (
                run["command"] != protocol["command"]
                or protocol["server_limit"] != 8
                or protocol["physical_cores"] != 8
                or run["job_affinity_mask"] != protocol["mask"]
                or run["coordinator_affinity_mask"] != protocol["mask"]
                or run["remaining_after_cleanup"]
                or run["verified_tree_empty_s"] is None
                or run.get("supervisor_intervention")
            ):
                raise ValueError(f"Invalid generated-suite run in {path}")
            start = run["launch_utc_ns"]
            if intervals and intervals[-1]["empty_ns"] >= start:
                raise ValueError(f"Order or cleanup overlap at {path}")
            intervals.append(
                dict(
                    arm=path.name,
                    start_ns=start,
                    empty_ns=start + round(run["verified_tree_empty_s"] * 1e9),
                )
            )
            arm = metrics(path)
            if arm["cases"]["missing_final"] or arm["cases"]["repeated_final"]:
                raise ValueError(f"Incomplete case ledger at {path}")
            arm["native_faults"] = read(path / "summary.json")["faults"]
            arm["stock_rpc_diagnostics"] = stock_rpc_diagnostics(
                (path / "run.log").read_text(encoding="utf-8", errors="replace")
            )
            faults = (
                arm["native_faults"]
                if mode in ("compatible", "scheduled")
                else arm["stock_rpc_diagnostics"]
            )
            arm["faults_by_case"] = Counter(f["case"] for f in faults)
            arm["runner"] = protocol["runtime_binaries"]["slang-test.exe"]
            arm["worker"] = protocol["runtime_binaries"]["test-server.exe"]
            arms[path.name] = arm
        methods = {
            m: native_method_sequences(paths[m]) for m in ("compatible", "scheduled")
        }
        for before, after in zip(modes, modes[1:]):
            left, right = paths[before], paths[after]
            a, b = arms[left.name], arms[right.name]
            if before != "stock" and (
                a["worker"] != b["worker"]
                or (before != "control" and a["runner"] != b["runner"])
            ):
                raise ValueError(
                    f"Unexpected binary change at {left.name} to {right.name}"
                )
            diffs = StringIO()
            check = compare(left, right, diffs)
            changes = None
            if before in methods and after in methods:
                lhs, rhs = methods[before], methods[after]
                changes = {
                    case: [lhs.get(case), rhs.get(case)]
                    for case in lhs.keys() | rhs.keys()
                    if lhs.get(case) != rhs.get(case)
                }
            steps.append(
                dict(
                    before=before,
                    after=after,
                    rep=rep,
                    wall_change_s=b["wall_s"] - a["wall_s"],
                    case_differences=[
                        json.loads(line) for line in diffs.getvalue().splitlines()
                    ],
                    changed_programs=check["different_products"],
                    changed_fault_counts={
                        case: [a["faults_by_case"][case], b["faults_by_case"][case]]
                        for case in sorted(
                            a["faults_by_case"].keys() | b["faults_by_case"].keys()
                        )
                        if a["faults_by_case"][case] != b["faults_by_case"][case]
                    },
                    recordings=[
                        check[k]
                        for k in ("matched_sessions", "stock_sessions", "port_sessions")
                    ],
                    changed_native_requests=changes,
                )
            )
    dest.mkdir(parents=True, exist_ok=True)
    save(
        dest / "generated-patch-steps.json",
        dict(
            revision=BASE,
            selection=selection,
            cpu_mask=cpu_mask,
            arms=arms,
            steps=steps,
            intervals=intervals,
        ),
    )
    write_measurements(dest, modes, arms, steps)


def write_measurements(dest, modes, arms, steps):
    titles = (
        "Rebuilt control and native worker",
        "Adaptive buffer",
        "Blocking worker input",
        "Supervision, bounded reads and compatible scheduler",
        "History order and resource mixing",
    )
    lines = [
        "# Incremental patch timings on the full generated suite",
        "",
        "Two Windows Release repetitions used eight physical performance cores and eight test servers. "
        "The second repetition reversed the run order. Each elapsed change subtracts the preceding "
        "configuration's wall time in the same repetition. A negative value means the suite finished earlier.",
        "",
        "| Change from preceding configuration | R1 elapsed change s | R2 elapsed change s | Different case histories R1 / R2 | Cases with different observed fault counts R1 / R2 |",
        "|---|---:|---:|---:|---:|",
    ]
    for title, mode in zip(titles, modes[1:], strict=True):
        first, second = [s for s in steps if s["after"] == mode]
        lines.append(
            f"| {title} | {first['wall_change_s']:+.2f} | {second['wall_change_s']:+.2f} | "
            f"{len(first['case_differences'])} / {len(second['case_differences'])} | "
            f"{len(first['changed_fault_counts'])} / {len(second['changed_fault_counts'])} |"
        )
    lines += [
        "",
        "## Absolute timings and native faults",
        "",
        "Stock, control, buffer and blocking use the stock coordinator's console diagnostics. "
        "Compatible and scheduled use the supervisor event ledger. The two sources can report a worker loss "
        "at different levels of detail. Only compatible and scheduled record every native request, attempt and replay.",
        "",
        "| Configuration | R1 / R2 elapsed s | Mean cores R1 / R2 | Peak tree GiB R1 / R2 | Observed RPC diagnostics or worker faults R1 / R2 |",
        "|---|---:|---:|---:|---:|",
    ]
    for mode in modes:
        pair = [arms[f"release-generated-{mode}-r{rep}"] for rep in (1, 2)]
        cells = [
            " / ".join(f"{r[k]:.2f}" for r in pair)
            for k in ("wall_s", "mean_cores", "peak_gib")
        ]
        key = (
            "native_faults"
            if mode in ("compatible", "scheduled")
            else "stock_rpc_diagnostics"
        )
        lines.append(
            "| "
            + " | ".join([mode, *cells, " / ".join(str(len(r[key])) for r in pair)])
            + " |"
        )
    lines += ["", "## Workload differences", ""]
    for step in steps:
        matched, left, right = step["recordings"]
        details = []
        if matched != left or matched != right:
            details.append(
                f"{matched} normalized recordings matched out of {left} and {right}, respectively."
            )
        if step["changed_programs"]:
            details.append(
                "Native executable differences occurred in "
                + ", ".join(step["changed_programs"])
                + "."
            )
        for item in step["case_differences"]:
            a, b = item["stock"], item["port"]
            left_reports = ", ".join(a["reports"]) if a else "absent"
            right_reports = ", ".join(b["reports"]) if b else "absent"
            details.append(
                f"The reports for `{item['case']}` were `{left_reports}` and `{right_reports}`."
            )
        if details:
            lines += [
                f"{step['before']} → {step['after']} in R{step['rep']}. "
                + " ".join(details),
                "",
            ]
    history = [s for s in steps if s["after"] == "scheduled"]
    lines += [
        "",
        f"Compatible and history order differed in per-case native request sequences for "
        f"{len(history[0]['changed_native_requests'])} cases in R1 and {len(history[1]['changed_native_requests'])} in R2. "
        "Each sequence includes the native method, attempt and transport replay. "
        "The execution-time observations include any failed requests and recovery. "
        "The aggregate worker-fault count alone cannot establish equal work.",
        "",
        "[Binary identities, per-run measurements, direct case and output comparisons, and measured intervals](generated-patch-steps.json)",
        "",
    ]
    (dest / "generated-patch-steps.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "corrected", "dest", "harness"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness.resolve()))
    from host_lock import local_experiment

    with local_experiment():
        report(args.root.resolve(), args.corrected.resolve(), args.dest.resolve())
