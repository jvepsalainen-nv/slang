"""Run full default suites, one physical core per server, on three frozen Windows implementations."""

import argparse
from itertools import permutations
from pathlib import Path
import sys
import time

from archive_evidence import digest
from replay_trial_review import read, save
from stock_port_build import PROJECT
from stock_port_trial import run_arm


def select_physical(topology, count):
    selected = {}
    for cpu in sorted(
        (c for c in topology if c["group"] == 0), key=lambda c: (-c["efficiency"], c["logical"])
    ):
        selected.setdefault(cpu["core"], cpu["logical"])
    logical = list(selected.values())[:count]
    if len(logical) != count:
        raise ValueError(f"Host has fewer than {count} distinct physical cores in group zero")
    return logical


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("out", "builds", "corrected", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from stage import stage

    topology, _ = performance_cores(8)

    def allocation(count):
        return topology, select_physical(topology, count)

    counts = (8, 16, 4, 2, 1)
    sides = ("stock", "scheduled", "prototype")
    orders = list(permutations(sides))
    plan = [
        dict(cfg=cfg, cores=count, sides=list(orders[(2 * i + j) % len(orders)]))
        for i, count in enumerate(counts)
        for j, cfg in enumerate(("Release", "Debug"))
    ]
    manifest = dict(
        suite="default",
        plan=plan,
        logical={str(n): allocation(n)[1] for n in counts},
        topology=topology,
        inputs={cfg: read(args.corrected / cfg / "binaries.json") for cfg in ("Release", "Debug")},
        history_sha256=digest(
            args.corrected.parent / "production-trial/v3/resources-default-8/history.json"
        ),
    )
    path = args.out / "plan.json"
    if path.exists() and read(path) != manifest:
        raise ValueError("Host topology or matrix inputs have changed since sweep launch")
    save(path, manifest)
    for row in plan:
        cfg, count = row["cfg"], row["cores"]
        source = (
            PROJECT.parent / "slang"
            if cfg == "Release"
            else args.corrected.parent / "ci-configurations/debug-fixture"
        )
        for side in row["sides"]:
            name = f"{cfg.lower()}-default-{count}c-{count}s-{side}"
            if (args.out / "arms" / name / "summary.json").exists():
                continue
            if side == "scheduled":
                while not (args.builds / cfg / "binaries.json").exists():
                    time.sleep(3)
            with local_experiment():
                run_arm(
                    args.out,
                    args.corrected,
                    source,
                    cfg,
                    "default",
                    side,
                    1,
                    stage,
                    allocation,
                    matched_count=count,
                    builds=args.builds,
                )


if __name__ == "__main__":
    main()
