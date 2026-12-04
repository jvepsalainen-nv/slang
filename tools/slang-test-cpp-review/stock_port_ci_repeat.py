"""Repeat the full Release CPU CI arm after the determinant LLVM output-open failure."""

import argparse
import gzip
import json
from pathlib import Path
import sys

from archive_evidence import bundle, digest
from replay_trial_review import read, save
from stock_port_build import BASE, PROJECT
from stock_port_fixtures import compare_fixture, inventory
from stock_port_review import compare, ledger, metrics
from stock_port_trial import run_arm
from strong_scaling import native_method_sequences

SOURCE = "tests/autodiff-dstdlib/determinant.slang"
CASE = SOURCE + " (llvm)"
PRODUCT = SOURCE + ".llvm.actual.txt"


def run(ports, corrected, harness):
    sys.path.insert(0, str(harness))
    from four_core_trial import performance_cores
    from host_lock import local_experiment
    from output_audit import staged_blobs
    from stage import stage

    root = ports.parent / "release-ci-output-recheck"
    source = PROJECT.parent / "slang"
    with local_experiment():
        run_arm(
            root,
            corrected,
            source,
            "Release",
            "cpu",
            "scheduled",
            2,
            stage,
            performance_cores,
            builds=ports,
        )
        first = ports / "arms/release-cpu-scheduled-r1"
        repeat = root / "arms/release-cpu-scheduled-r2"
        arms = {
            "stock": corrected / "arms/release-nogpu-4c-4s-stock/primary",
            "original": first,
            "repeat": repeat,
        }
        protocols = {k: read(a / "protocol.json") for k, a in arms.items()}
        if (
            protocols["original"]["runtime_binaries"]
            != protocols["repeat"]["runtime_binaries"]
        ):
            raise ValueError("The scheduled CI binary or native SDK changed")
        dest = root / "audit"
        dest.mkdir(exist_ok=True)
        tracked = {
            p: v
            for p, v in staged_blobs(source, BASE, ".").items()
            if p != "external" and not p.startswith("external/")
        }
        producers = read(
            PROJECT
            / "tools/slang-test-cpp/review/outputs/default-control/single-writers.json"
        )
        inventories = {
            arm: inventory(arm, tracked, dest / (name + "-fixture.jsonl.gz"))
            for name, arm in arms.items()
        }
        rows = {}
        for name, arm in arms.items():
            fixture = Path(protocols[name]["fixture"])
            product = fixture / PRODUCT
            console = (arm / "run.log").read_text(encoding="utf-8", errors="replace")
            errors = [
                line
                for line in console.splitlines()
                if PRODUCT in line and "failed to open output file" in line
            ]
            row = metrics(arm)
            row["runner_sha256"] = digest(Path(protocols[name]["command"][0]))
            row["target"] = ledger(arm)[CASE]
            row["target_output_bytes"] = (
                product.stat().st_size if product.is_file() else None
            )
            row["target_output_sha256"] = digest(product) if product.is_file() else None
            if product.is_file():
                (dest / (name + "-determinant.actual.txt")).write_bytes(
                    product.read_bytes()
                )
            row["target_open_errors"] = errors
            if (arm / "events.jsonl").exists():
                with (arm / "events.jsonl").open(encoding="utf-8") as events:
                    row["target_events"] = [
                        r
                        for r in map(json.loads, events)
                        if r.get("case") == CASE
                        and r["event"] in ("dispatch", "ack", "worker_fault")
                    ]
            rows[name] = row
        comparisons = {}
        for x, y in (
            ("stock", "original"),
            ("stock", "repeat"),
            ("original", "repeat"),
        ):
            name = x + "-vs-" + y
            with gzip.open(
                dest / (name + "-cases.jsonl.gz"), "wt", encoding="utf-8"
            ) as stream:
                check = compare(arms[x], arms[y], stream)
            detail = compare_fixture(
                arms[x], arms[y], None, inventories, dest / name, producers
            )
            save(dest / (name + "-fixture.json"), detail)
            check["fixture_counts"] = detail["counts"]
            comparisons[name] = check
        lhs, rhs = [native_method_sequences(a) for a in (first, repeat)]
        changed = {
            case: [lhs.get(case), rhs.get(case)]
            for case in sorted(lhs.keys() | rhs.keys())
            if lhs.get(case) != rhs.get(case)
        }
        save(dest / "native-method-differences.json", changed)
        records = [
            bundle(
                root / "repeat.zip",
                [
                    p
                    for p in repeat.rglob("*")
                    if p.is_file() and p.name != "run.activity-live.jsonl"
                ],
                repeat,
            ),
            bundle(
                root / "comparisons.zip",
                [
                    p
                    for p in dest.rglob("*")
                    if p.is_file() and p.name != "input.slang-module"
                ],
                dest,
            ),
        ]
        save(
            root / "results.json",
            dict(
                records=rows,
                comparisons=comparisons,
                changed_native_cases=len(changed),
                archives=records,
            ),
        )
        for name, r in rows.items():
            print(
                name,
                r["target"]["reports"],
                r["target_output_bytes"],
                r["wall_s"],
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ports", "corrected", "harness"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    run(a.ports.resolve(), a.corrected.resolve(), a.harness.resolve())
