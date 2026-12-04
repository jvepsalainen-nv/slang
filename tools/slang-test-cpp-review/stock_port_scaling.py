"""Compare each matched-core run with the same runner's one-core default suite."""

import argparse
from pathlib import Path
import sys

from ci_config_review import cases, compare_programs
from replay_trial_review import read, save
from stock_port_core_review import LABELS, SIDES, directories
from stock_port_review import replay_inventory
from strong_scaling import native_method_sequences


def differences(left, right):
    return {
        k: [left.get(k), right.get(k)]
        for k in sorted(left.keys() | right.keys())
        if left.get(k) != right.get(k)
    }


def comparisons(root, review, cfg, reference=1, counts=(2, 4, 8, 16)):
    rows = {
        n: read(review / f"{cfg.lower()}-{n}c-{n}s.json") for n in (reference, *counts)
    }
    results = []
    for side in SIDES:
        original = directories(root, cfg, reference)[side]
        original_run = rows[reference]["runs"][side]
        first_cases = cases(original / "cases.jsonl")
        first_methods = native_method_sequences(original) if side != "stock" else None
        first_recordings, _ = replay_inventory(original)
        for n in counts:
            arm = directories(root, cfg, n)[side]
            current = rows[n]["runs"][side]
            if original_run["binaries"] != current["binaries"]:
                raise ValueError(f"Different worker, runner or SDK at {arm}")
            changed_cases = differences(first_cases, cases(arm / "cases.jsonl"))
            methods = None
            if first_methods is not None:
                methods = differences(first_methods, native_method_sequences(arm))
            products = compare_programs(original, arm)
            recordings, _ = replay_inventory(arm)
            fault_key = "stock_rpc_diagnostics" if side == "stock" else "faults"
            results.append(
                dict(
                    config=cfg,
                    side=side,
                    reference_cores=reference,
                    cores=n,
                    reference_wall_s=original_run["wall_s"],
                    wall_s=current["wall_s"],
                    elapsed_ratio=original_run["wall_s"] / current["wall_s"],
                    case_changes=changed_cases,
                    native_method_changes=methods,
                    executable_changes=[
                        p["name"] for p in products["changed"] if not p["equivalent"]
                    ],
                    matched_recordings=(first_recordings & recordings).total(),
                    reference_recordings=first_recordings.total(),
                    recordings=recordings.total(),
                    reference_exit=original_run["exit"],
                    exit=current["exit"],
                    reference_faults=len(original_run[fault_key]),
                    faults=len(current[fault_key]),
                )
            )
    return results


def write_report(root, review):
    checks = [
        row for cfg in ("Release", "Debug") for row in comparisons(root, review, cfg)
    ]
    save(review / "scaling-workload.json", checks)
    lines = [
        "# Workload differences from one core and one test server",
        "",
        "Each row compares a runner with its own one-core run in the same build. "
        "The elapsed ratio divides the one-core wall time by the listed run’s wall time. "
        "Different case histories include selection, first attempts, retries and final verdicts. "
        "For the two scheduled runners the trace also exposes every native method, attempt and transport replay per case. "
        "Stock records console diagnostics and case histories. Its native method counts are unavailable.",
        "",
        "| Build | Runner | Cores and servers | Elapsed ratio | Different case histories | Different native sequences | Different executables | Matched / one-core / listed recordings | RPC diagnostics or faults, one-core / listed |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in checks:
        native = r["native_method_changes"]
        lines.append(
            f"| {r['config']} | {LABELS[r['side']]} | {r['cores']} | {r['elapsed_ratio']:.2f}× | "
            f"{len(r['case_changes'])} | {len(native) if native is not None else 'Unavailable'} | "
            f"{len(r['executable_changes'])} | {r['matched_recordings']} / {r['reference_recordings']} / {r['recordings']} | "
            f"{r['reference_faults']} / {r['faults']} |"
        )
    lines += [
        "",
        "An elapsed ratio that spans different histories, outputs or transport faults includes the time spent on those differences. "
        "Stock diagnostic counts are console occurrences. The scheduled runners report supervisor events. "
        "The sixteen-core allocation includes eight efficiency cores. [Cases, native sequences, exit codes and exact timings](scaling-workload.json) · [Per-run outputs, CPU, memory and cleanup](measurements.md)",
        "",
    ]
    (review / "scaling-workload.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "review", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment

    with local_experiment():
        write_report(args.root, args.review)
