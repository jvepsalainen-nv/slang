"""Audit each stock-port arm against its authoritative stock selection and package the measurements."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
import json
from pathlib import Path
from statistics import median

from archive_evidence import bundle, digest
from ci_config_review import cases, compare_programs
from stock_port_fixtures import inventory, compare_fixture
from replay_trial_review import read, save

# Generated timings run twice in opposite order. Other selections have one local pair per mode.
MODES = {
    ("Release", "generated"): ("stock", "control", "buffer", "blocking", "compatible", "scheduled"),
    ("Release", "cpu"): ("control", "buffer", "blocking", "compatible", "scheduled"),
    ("Debug", "cpu"): ("blocking", "scheduled"),
    ("Release", "default"): ("stock", "blocking", "scheduled"),
}
LABELS = {
    "stock": "Frozen stock",
    "control": "Matched build, original buffer",
    "buffer": "Adaptive buffer",
    "blocking": "Adaptive buffer + blocking input",
    "compatible": "Supervised scheduler, compatible order",
    "scheduled": "Supervised scheduler, history order",
}
DLLS = ("slang-compiler.dll", "slang-unit-test-tool.dll", "slang-glslang.dll")


def metrics(directory):
    run = read(directory / "run.json")
    wall = run["parent_wall_s"]
    return dict(
        wall_s=wall,
        mean_cores=(run["tree_kernel_cpu_s"] + run["tree_user_cpu_s"]) / wall,
        peak_gib=run["peak_job_commit_bytes"] / 2**30,
        exit=run["exit_code"],
        grace=run["survivors"]["processes"],
        remaining=run["remaining_after_cleanup"],
        intervention=run.get("supervisor_intervention"),
        cases=read(directory / "cases-summary.json"),
    )


@lru_cache(maxsize=32)
def ledger(directory):
    return cases(directory / "cases.jsonl")


def workload_args(protocol):
    args = iter(protocol["command"][1:])
    result = []
    for arg in args:
        if arg in ("-test-schedule-history", "--cpp-schedule", "--cpp-history"):
            next(args)
        elif arg not in ("-dependency-safe-schedule", "-blocking-test-server-input"):
            result.append(arg)
    return result


@lru_cache(maxsize=32)
def replay_inventory(directory):
    path = directory / "recordings.json"
    if not path.exists():
        path = directory.parent / "replay-sessions.json"
    rows = read(path)
    return (
        Counter((r["root"], tuple(sorted(r["fixture_and_sdk_members"].items()))) for r in rows),
        [r["directory"] for r in rows if r["issue"] or r["known_damage"]],
    )


@lru_cache(maxsize=32)
def verify_programs(directory):
    inventory = read(directory / "programs.json")
    for name, info in inventory.items():
        if digest(directory / "native-programs" / name) != info["raw_sha256"]:
            raise ValueError(f"Program {name} has changed at {directory}")


def verify_binary_roles(root, corrected, protocol, cfg, mode):
    builds = read(root / cfg / "binaries.json")
    control = read(corrected / cfg / "binaries.json")
    hashes = protocol["runtime_binaries"]
    expected_worker = control["stock" if mode == "stock" else "build"]["test-server.exe"]
    if mode == "stock":
        expected_runner = control["stock"]["slang-test.exe"]
    else:
        expected_runner = builds["matched-control" if mode == "control" else "ported"]
    if hashes["test-server.exe"] != expected_worker or hashes["slang-test.exe"] != expected_runner:
        raise ValueError(f"Invalid {cfg} worker or runner in {mode}")
    if any(hashes[name] != control["stock"][name] for name in DLLS[:2]):
        raise ValueError(f"Unexpected {cfg} compiler or unit binary in {mode}")


def compare(left, right, stream):
    source, target = [read(d / "protocol.json") for d in (left, right)]
    for key in ("revision", "logical", "server_limit", "mask", "physical_cores"):
        if source[key] != target[key]:
            raise ValueError(f"{key} differs between {left} and {right}")
    if workload_args(source) != workload_args(target):
        raise ValueError(f"Different selection between {left} and {right}")
    environments = [
        {k: v for k, v in control["env"].items() if k != "SLANG_CPP_EVENTS"}
        for control in (source, target)
    ]
    if environments[0] != environments[1]:
        raise ValueError(f"Different test environment at {right}")
    sdk = Path(source["command"][0]).parent
    left_dlls = source.get("runtime_binaries") or {name: digest(sdk / name) for name in DLLS}
    if any(left_dlls[name] != target["runtime_binaries"][name] for name in DLLS):
        raise ValueError(f"Different compiler or module at {right}")
    a, b = ledger(left), ledger(right)
    different = 0
    for case in sorted(a.keys() | b.keys()):
        if a.get(case) != b.get(case):
            different += 1
            stream.write(
                json.dumps(dict(arm=right.name, case=case, stock=a.get(case), port=b.get(case)))
                + "\n"
            )
    for directory in (left, right):
        verify_programs(directory)
    products = compare_programs(left, right)
    original, old_errors = replay_inventory(left)
    port, new_errors = replay_inventory(right)
    summary = read(right / "summary.json")
    return dict(
        reference=str(left),
        case_differences=different,
        products=products,
        different_products=[r["name"] for r in products["changed"] if not r["equivalent"]],
        matched_sessions=(original & port).total(),
        stock_sessions=original.total(),
        port_sessions=port.total(),
        stock_recording_issues=old_errors,
        port_recording_issues=new_errors,
        schedule=summary["schedule"],
        faults=summary["faults"],
    )


def report(root, corrected, dest, ci):
    dest.mkdir(exist_ok=True, parents=True)
    records, comparisons, archives = {}, {}, []
    groups = defaultdict(list)
    intervals = list(read(ci / "local-intervals.json")["runs"])
    from output_audit import staged_blobs

    fixtures, fixtures_checked, tracked = {}, {}, {}
    manifests = root / "fixture-audit"
    manifests.mkdir(exist_ok=True)
    original_review = Path(__file__).resolve().parents[1] / "slang-test-cpp/review"
    producers = read(original_review / "outputs/default-control/single-writers.json")
    with gzip.open(dest / "case-differences.jsonl.gz", "wt", encoding="utf-8") as stream:
        for (cfg, suite), modes in MODES.items():
            for rep in range(1, 3 if suite == "generated" else 2):
                prefix = f"{cfg.lower()}-{suite}-"
                left = (
                    corrected / "arms" / f"{cfg.lower()}-nogpu-4c-4s-stock" / "primary"
                    if suite == "cpu"
                    else root / "arms" / (prefix + f"stock-r{rep}")
                )
                stock_key = prefix + f"stock-r{rep}"
                records[stock_key] = metrics(left)
                for mode in modes:
                    key = prefix + f"{mode}-r{rep}"
                    directory = root / "arms" / key
                    run = read(directory / "run.json")
                    protocol = read(directory / "protocol.json")
                    verify_binary_roles(root, corrected, protocol, cfg, mode)
                    if (
                        protocol["command"] != run["command"]
                        or run["job_affinity_mask"] != protocol["mask"]
                        or run["coordinator_affinity_mask"] != protocol["mask"]
                    ):
                        raise ValueError(f"Different executable or affinity at {key}")
                    records[key] = metrics(directory)
                    row = read(directory / "summary.json")
                    if (row["arm"], row["config"], row["suite"], row["mode"], row["rep"]) != (
                        key,
                        cfg,
                        suite,
                        mode,
                        rep,
                    ):
                        raise ValueError(f"Misidentified arm {key}")
                    groups[(cfg, suite, mode)].append((records[stock_key], records[key]))
                    if mode != "stock":
                        comparisons[key] = compare(left, directory, stream)
                        if cfg not in tracked:
                            revision = protocol["revision"]
                            repo = (
                                Path(__file__).resolve().parents[3] / "slang"
                                if cfg == "Release"
                                else corrected.parent / "ci-configurations/debug-fixture"
                            )
                            tracked[cfg] = {
                                p: v
                                for p, v in staged_blobs(repo, revision, ".").items()
                                if p != "external" and not p.startswith("external/")
                            }
                        for arm, name in ((left, stock_key), (directory, key)):
                            if arm not in fixtures:
                                fixtures[arm] = inventory(
                                    arm, tracked[cfg], manifests / (name + ".jsonl.gz")
                                )
                        repeat = None
                        if suite == "generated":
                            repeat = root / "arms" / (prefix + f"stock-r{3 - rep}")
                        elif suite == "cpu":
                            repeat = (
                                corrected / "arms" / f"{cfg.lower()}-nogpu-4c-8s-stock" / "primary"
                            )
                        fixtures_checked[key] = compare_fixture(
                            left, directory, repeat, fixtures, manifests / key, producers
                        )
                    intervals.append(
                        dict(
                            arm=key,
                            source="stock-ports",
                            launch_ns=run["launch_utc_ns"],
                            empty_ns=run["launch_utc_ns"]
                            + round(run["verified_tree_empty_s"] * 1e9),
                        )
                    )
                    files = [
                        p
                        for p in directory.rglob("*")
                        if p.is_file() and p.name != "run.activity-live.jsonl"
                    ]
                    archives.append(bundle(dest / (key + ".zip"), files, directory))
    intervals.sort(key=lambda i: i["launch_ns"])
    gap = min((b["launch_ns"] - a["empty_ns"]) / 1e9 for a, b in zip(intervals, intervals[1:]))
    if gap <= 0:
        raise ValueError(f"Overlapping workstation timings, gap {gap}s")
    for cfg in ("Release", "Debug"):
        directory = root / "controls" / cfg
        smoke = read(directory / "completed.json")
        if len(smoke) != 9 or any(r["exit"] for r in smoke):
            raise ValueError(f"Incomplete controls for {cfg}")
        files = [
            p
            for p in directory.rglob("*")
            if p.is_file() and p.relative_to(directory).parts[0] != cfg
        ]
        archives.append(bundle(dest / (cfg.lower() + "-controls.zip"), files, directory))
    fixture_files = list(manifests.glob("*.jsonl.gz")) + list(
        manifests.glob("*/output-triage.json")
    )
    archives.append(bundle(dest / "fixture-outputs.zip", fixture_files, manifests))
    save(dest / "fixture-comparisons.json", fixtures_checked)
    patch_control = root / "patch-control"
    patch_results = read(patch_control / "results.json")
    if len(patch_results["tests"]) != 6:
        raise ValueError("Missing portable build-switch controls")
    controls = [
        p
        for p in patch_control.rglob("*")
        if p.is_file()
        and (
            p.suffix in (".cmd", ".log", ".json")
            and "Release" not in p.relative_to(patch_control).parts
            and "suite" not in p.relative_to(patch_control).parts
        )
    ]
    archives.append(bundle(dest / "applied-series-control.zip", controls, patch_control))
    files = [
        root / cfg / file
        for cfg in ("Release", "Debug")
        for file in (
            "driver.patch",
            "matched-control.cmd",
            "matched-control.log",
            "ported.cmd",
            "ported.log",
            "binaries.json",
        )
    ]
    archives.append(bundle(dest / "builds.zip", files, root))
    save(dest / "intervals.json", dict(min_gap_s=gap, runs=intervals))
    history = corrected.parent / "production-trial/v3"
    costs = {
        suite: digest(history / f"resources-{suite}-8" / "history.json")
        for suite in ("default", "generated")
    }
    if costs != read(corrected / "fixed/matrix.json")["history"]:
        raise ValueError("The scheduled arms used unexpected cost inputs")
    save(
        dest / "results.json",
        dict(records=records, comparisons=comparisons, archives=archives, history_sha256=costs),
    )
    lines = [
        "# Windows stock-runner port measurements",
        "",
        "All wall times include native file and unit selections and their normal retries. Generated times are medians "
        "of two runs in reverse order. The other rows each have one measured pair. CPU means are whole-job CPU seconds "
        "divided by elapsed seconds. Memory is the Windows Job Object peak committed memory. Each process tree ran alone "
        "on the workstation with one physical performance core per server.",
        "",
        "A percentage requires matching reported case histories, exit codes, native executables and recording inventories "
        "in every repetition. The fixture audit below covers the remaining retained outputs.",
        "",
        "| Selection | Servers / cores | Stock configuration under test | Frozen stock s | Measured s | Observed wall-time reduction | Mean cores | Peak GiB |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for (cfg, suite, mode), pairs in groups.items():
        lhs, rhs = zip(*pairs)
        a, b = [median(r["wall_s"] for r in arm) for arm in (lhs, rhs)]
        n = 4 if suite == "cpu" else 8
        reduction = "Reference"
        if mode != "stock":
            checks = [
                comparisons[f"{cfg.lower()}-{suite}-{mode}-r{rep}"]
                for rep in range(1, len(pairs) + 1)
            ]
            if any(c["case_differences"] for c in checks) or any(
                x["exit"] != y["exit"] for x, y in pairs
            ):
                reduction = "Different case history or exit"
            elif any(
                c["different_products"]
                or not (
                    c["matched_sessions"] == c["stock_sessions"] == c["port_sessions"]
                )
                for c in checks
            ):
                reduction = "Different executables or recordings"
            else:
                reduction = f"{100 * (1 - b / a):.1f}%"
        lines.append(
            f"| {cfg} {suite} | {n}/{n} | {LABELS[mode]} | {a:.2f} | {b:.2f} | "
            f"{reduction} | {median(r['mean_cores'] for r in rhs):.2f} | {median(r['peak_gib'] for r in rhs):.2f} |"
        )
    lines += [
        "",
        "## Parity and cleanup",
        "",
        "| Arm | Compared cases | Different histories | Different programs | Matching / stock / port sessions | Stock / port exit | Port survivors at grace / after cleanup |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for key, check in comparisons.items():
        row = records[key]
        cfg, suite, _, rep = key.split("-")
        base = records[f"{cfg}-{suite}-stock-{rep}"]
        lines.append(
            f"| {key} | {row['cases']['unique']:,} | {check['case_differences']} | {len(check['different_products'])} | "
            f"{check['matched_sessions']} / {check['stock_sessions']} / {check['port_sessions']} | {base['exit']} / {row['exit']} | "
            f"{row['grace']} / {row['remaining']} |"
        )
    lines += [
        "",
        "[All measurements, supervisor events and comparisons](results.json) · "
        "[Every differing case history](case-differences.jsonl.gz) · [Measured intervals](intervals.json)",
        "",
    ]
    lines += [
        "## Retained fixture outputs",
        "",
        "Every staged fixture was compared with the tracked inputs from its source revision. The audit covers created, modified and missing files across the suite. Automatically named recordings are matched separately by their complete payloads. Residual classifications retain differences in numeric shader output and shared writer order for review.",
        "",
        "[Comparison by arm and path](fixture-comparisons.json) · [Raw fixture change inventories and native metadata checks](fixture-outputs.zip)",
        "",
    ]
    (dest / "measurements.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "corrected", "dest", "ci", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    import sys

    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment

    with local_experiment():
        report(args.root, args.corrected, args.dest, args.ci)
