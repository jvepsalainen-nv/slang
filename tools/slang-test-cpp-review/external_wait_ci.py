"""Compare yield and timed external-child waits on the original local Debug CPU CI selection."""

import argparse
import gzip
import os
from pathlib import Path
import re
import shutil
import sys

from archive_evidence import bundle, digest
from replay_trial_review import read, save
from stock_port_build import DEBUG_BASE, PROJECT
from stock_port_fixtures import compare_fixture, inventory
from stock_port_review import compare, metrics
from stock_port_trial import run_arm
from strong_scaling import native_method_sequences


def run(sweep, ports, corrected, harness):
    sys.path.insert(0, str(harness))
    from four_core_trial import performance_cores
    from host_lock import local_experiment
    from output_audit import staged_blobs
    from stage import stage

    parent = sweep.parent / "external-process-wait"
    root = parent / "ci"
    sdk = root / "builds/Debug"
    source = corrected.parent / "ci-configurations/debug-fixture"
    binary = parent / "build/slang-test.exe"
    controls = read(parent / "results.json")
    if len(controls["runs"]) != 6 or digest(binary) != controls["instrumented"]:
        raise ValueError(
            "The matched focus experiment and its original diagnostic binary are required"
        )
    original = ports / "arms/debug-cpu-scheduled-r1"
    official = corrected / "arms/debug-nogpu-4c-4s-stock/primary"
    arms = {"stock": official, "frozen": original}
    for mode in ("wait", "yield"):
        with local_experiment():
            (sdk / "ported").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(binary, sdk / "ported/slang-test.exe")
            save(sdk / "binaries.json", dict(ported=controls["instrumented"]))
            arm = root / mode / "arms/debug-cpu-scheduled-r1"
            arms[mode] = arm
            # The normal CI driver preserves this private coordinator-only diagnostic switch.
            old = os.environ.pop("SLANG_TRIAL_EXTERNAL_WAIT", None)
            try:
                if mode == "wait":
                    os.environ["SLANG_TRIAL_EXTERNAL_WAIT"] = "1"
                run_arm(
                    root / mode,
                    corrected,
                    source,
                    "Debug",
                    "cpu",
                    "scheduled",
                    1,
                    stage,
                    performance_cores,
                    builds=sdk.parent,
                )
            finally:
                os.environ.pop("SLANG_TRIAL_EXTERNAL_WAIT", None)
                if old is not None:
                    os.environ["SLANG_TRIAL_EXTERNAL_WAIT"] = old
            p = read(arm / "protocol.json")
            if (p["physical_cores"], p["server_limit"], p["revision"]) != (
                4,
                4,
                DEBUG_BASE,
            ):
                raise ValueError(f"Different Debug CI selection at {arm}")
            if p["runtime_binaries"]["slang-test.exe"] != controls["instrumented"]:
                raise ValueError(f"Changed diagnostic executable at {arm}")
            save(
                arm / "external-wait-mode.json",
                dict(
                    mode=mode,
                    binary=controls["instrumented"],
                    SLANG_TRIAL_EXTERNAL_WAIT="1" if mode == "wait" else None,
                ),
            )
    with local_experiment():
        tracked = {
            p: v
            for p, v in staged_blobs(source, DEBUG_BASE, ".").items()
            if p != "external" and not p.startswith("external/")
        }
        producers = read(
            PROJECT
            / "tools/slang-test-cpp/review/outputs/default-control/single-writers.json"
        )
        dest = root / "review"
        dest.mkdir(exist_ok=True)
        inventories = {
            arm: inventory(arm, tracked, dest / (name + "-fixture.jsonl.gz"))
            for name, arm in arms.items()
        }
        records, comparisons = {}, {}
        for name, arm in arms.items():
            row = metrics(arm)
            r = read(arm / "run.json")
            row["parent_cpu_s"] = r["parent_cpu_s"]
            row["tree_cpu_s"] = r["tree_user_cpu_s"] + r["tree_kernel_cpu_s"]
            row["runner"] = digest(Path(r["command"][0]))
            calls = re.findall(
                r"external-child-wait tid=\d+ empty=(\d+) cpu100ns=(\d+)",
                (arm / "run.log").read_text(encoding="utf-8", errors="replace"),
            )
            if bool(calls) != (name in ("wait", "yield")):
                raise ValueError(f"Unexpected instrumentation coverage at {arm}")
            if calls:
                row.update(
                    wait_calls=len(calls),
                    empty_polls=sum(int(x) for x, _ in calls),
                    loop_cpu_s=sum(int(t) for _, t in calls) / 1e7,
                )
            records[name] = row
        methods = {
            n: native_method_sequences(arms[n]) for n in ("frozen", "wait", "yield")
        }
        for x, y in (
            ("stock", "yield"),
            ("stock", "wait"),
            ("frozen", "yield"),
            ("yield", "wait"),
        ):
            name = x + "-vs-" + y
            with gzip.open(
                dest / (name + "-cases.jsonl.gz"), "wt", encoding="utf-8"
            ) as diffs:
                check = compare(arms[x], arms[y], diffs)
            detail = compare_fixture(
                arms[x], arms[y], None, inventories, dest / name, producers
            )
            save(dest / (name + "-fixture-comparison.json"), detail)
            check["fixture_counts"] = detail["counts"]
            if x in methods:
                lhs, rhs = methods[x], methods[y]
                check["different_native_sequences"] = {
                    case: [lhs.get(case), rhs.get(case)]
                    for case in sorted(lhs.keys() | rhs.keys())
                    if lhs.get(case) != rhs.get(case)
                }
            comparisons[name] = check
        bundles = [
            bundle(
                root / (mode + ".zip"),
                [
                    p
                    for p in arms[mode].rglob("*")
                    if p.is_file() and p.name != "run.activity-live.jsonl"
                ],
                arms[mode],
            )
            for mode in ("yield", "wait")
        ]
        bundles.append(
            bundle(
                root / "comparisons.zip",
                [
                    p
                    for p in dest.rglob("*")
                    if p.is_file() and p.name != "input.slang-module"
                ],
                dest,
            )
        )
        save(
            root / "results.json",
            dict(records=records, comparisons=comparisons, archives=bundles),
        )
        for name, r in records.items():
            print(name, r["wall_s"], r["parent_cpu_s"], r.get("loop_cpu_s"), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sweep", "ports", "corrected", "harness"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    run(
        a.sweep.resolve(), a.ports.resolve(), a.corrected.resolve(), a.harness.resolve()
    )
