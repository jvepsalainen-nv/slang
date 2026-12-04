"""Audit each three-way full-suite result as soon as the matched core count completes."""

import argparse
import gzip
import re
from pathlib import Path
from statistics import median
import sys
import time

from archive_evidence import bundle
from replay_trial_review import read, save
from stock_port_fixtures import inventory, compare_fixture
from stock_port_review import compare, metrics, workload_args
from stock_port_build import PROJECT, BASE, DEBUG_BASE

SIDES = ("stock", "prototype", "scheduled")
LABELS = {"stock": "Stock", "prototype": "Independent prototype", "scheduled": "Ported stock"}


def stock_rpc_diagnostics(console):
    return [
        match.groupdict()
        for match in re.finditer(
            r"^\[(?P<case>[^\r\n]+?)\] (?P<outcome>test server (?:did not answer|lost|could not be sent to))"
            r" in (?P<phase>\S+) on request #(?P<ordinal>\d+) of this connection "
            r"\(it had answered \d+\): (?P<detail>[^\r\n]*)",
            console,
            re.M,
        )
    ]


def directories(root, cfg, n):
    return {s: root / "arms" / f"{cfg.lower()}-default-{n}c-{n}s-{s}" for s in SIDES}


def audit(root, builds, dest, manifest, cfg, n, tracked, producers, known):
    arms = directories(root, cfg, n)
    results, comparisons, archives, fixtures = {}, {}, [], {}
    tag = f"{cfg.lower()}-{n}c-{n}s"
    out = root / "audit" / tag
    out.mkdir(parents=True, exist_ok=True)
    mask = hex(sum(1 << cpu for cpu in manifest["logical"][str(n)]))
    for side, arm in arms.items():
        p = read(arm / "protocol.json")
        metric = read(arm / "run.json")
        exe = "slang-test-cpp.exe" if side == "prototype" else "slang-test.exe"
        identities = manifest["inputs"][cfg]
        hashes = p["runtime_binaries"]
        runner = (
            read(builds / cfg / "binaries.json")["ported"]
            if side == "scheduled"
            else identities["stock" if side == "stock" else "build"][exe]
        )
        worker = identities["stock" if side == "stock" else "build"]["test-server.exe"]
        if (
            p["physical_cores"] != n
            or p["server_limit"] != n
            or p["logical"] != manifest["logical"][str(n)]
            or p["mask"] != mask
            or metric["coordinator_affinity_mask"] != mask
            or metric["job_affinity_mask"] != mask
            or p["revision"] != (BASE if cfg == "Release" else DEBUG_BASE)
            or p["command"] != metric["command"]
            or workload_args(p) != ["-use-test-server", "-server-count", str(n)]
            or Path(p["command"][0]).name != exe
            or hashes[exe] != runner
            or hashes["test-server.exe"] != worker
            or any(
                hashes[k] != identities["stock"][k]
                for k in ("slang-compiler.dll", "slang-unit-test-tool.dll")
            )
        ):
            raise ValueError(f"Different binary, workload or allocation at {arm}")
        summary = read(arm / "summary.json")
        results[side] = dict(
            **metrics(arm),
            launch_ns=metric["launch_utc_ns"],
            empty_ns=metric["launch_utc_ns"] + round(metric["verified_tree_empty_s"] * 1e9),
            cpu_s=summary["cpu_s"],
            schedule=summary["schedule"],
            faults=summary["faults"],
            binaries=hashes,
            recording_issues=summary["replay_issues"],
            known_damaged_recordings=[
                r["directory"]
                for r in read(arm / "recordings.json")
                if (r["stream_sha256"], r["index_sha256"]) in known
            ],
        )
        console = (arm / "run.log").read_text(encoding="utf-8", errors="replace")
        if side == "stock":
            results[side]["stock_rpc_diagnostics"] = stock_rpc_diagnostics(console)
        busy = [
            device["gpu_busy_percent"]
            for sample in read(arm / "run.workers.json")
            for device in sample.get("nvidia", [])
            if device["index"] == 0 and device.get("gpu_busy_percent") is not None
        ]
        results[side]["gpu_busy"] = dict(
            samples=len(busy), median_percent=median(busy) if busy else None,
            peak_percent=max(busy, default=None),
        )
        results[side]["stock_file_retry_message"] = re.findall(
            r"^Retrying \d+ failed tests\.\.\.|^Too many failed tests for retry\(\d+\).*",
            console,
            re.M,
        )
        fixtures[arm] = inventory(arm, tracked, out / (side + "-fixture.jsonl.gz"))
        archives.append(
            bundle(
                dest / (arm.name + ".zip"),
                [p for p in arm.rglob("*") if p.is_file() and p.name != "run.activity-live.jsonl"],
                arm,
            )
        )
    from strong_scaling import native_method_sequences

    native = {s: native_method_sequences(arms[s]) for s in ("prototype", "scheduled")}
    proto, ported = native.values()
    changes = {
        k: dict(prototype=proto.get(k), port=ported.get(k))
        for k in sorted(proto.keys() | ported.keys())
        if proto.get(k) != ported.get(k)
    }
    save(out / "method-differences.json", changes)
    for side, methods in native.items():
        results[side]["native_requests"] = sum(map(len, methods.values()))
        results[side]["native_file_retry_cases"] = sorted(
            name
            for name, seq in methods.items()
            if not name.endswith(".internal") and any(attempt == 2 for _, attempt, _ in seq)
        )
    for original, port in (
        ("stock", "prototype"),
        ("stock", "scheduled"),
        ("prototype", "scheduled"),
    ):
        pair = original + "-vs-" + port
        with gzip.open(
            out / (pair + "-case-differences.jsonl.gz"), "wt", encoding="utf-8"
        ) as diffs:
            comparison = compare(arms[original], arms[port], diffs)
        if original == "stock":
            detail = compare_fixture(
                arms[original], arms[port], None, fixtures, out / pair, producers
            )
            save(out / (pair + "-fixture-comparison.json"), detail)
            comparison["fixture_counts"] = detail["counts"]
        comparisons[pair] = comparison
    archives.append(
        bundle(
            dest / (tag + "-comparisons.zip"),
            [p for p in out.rglob("*") if p.is_file() and p.name != "input.slang-module"],
            out,
        )
    )
    save(
        dest / (tag + ".json"),
        dict(
            cfg=cfg,
            cores=n,
            runs=results,
            comparisons=comparisons,
            changed_native_sequences=len(changes),
            archives=archives,
        ),
    )


def summarize(dest):
    rows = [read(p) for p in dest.glob("*c-*s.json")]
    rows.sort(key=lambda r: (r["cfg"] == "Debug", r["cores"]))
    lines = [
        "# Default Slang suite at matched physical cores and test servers",
        "",
        f"**{len(rows)} of 10 three-way comparisons audited.** Each row uses fresh Windows x64 stock, independent prototype and fully ported stock runs. The two scheduled variants use the same history and worker. Each side uses the same compiler, native unit modules, test selection and normal build-specific test options within its row. One timing per side and count. The 16-core setting uses eight performance and eight efficiency cores. All smaller settings use performance cores.",
        "",
        "| Build | Cores / servers | Stock s | Prototype s | Port s | Port time reduction vs stock | Port time reduction vs prototype | Stock / prototype / port mean cores | Stock / prototype / port peak GiB |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        a, b, c = [row["runs"][s] for s in SIDES]
        t = [r["wall_s"] for r in (a, b, c)]

        savings = []
        for i, side in enumerate(("stock", "prototype")):
            check = row["comparisons"][side + "-vs-scheduled"]
            if check["case_differences"] or (
                side == "prototype" and row["changed_native_sequences"]
            ):
                savings.append("Different attempts")
            elif check["different_products"]:
                savings.append("Different executables")
            elif not (check["stock_sessions"] == check["matched_sessions"] == check["port_sessions"]):
                savings.append("Different recordings")
            elif (a["stock_rpc_diagnostics"] if side == "stock" else b["faults"]) or c["faults"]:
                savings.append("Transport fault observed")
            else:
                savings.append(f"{100 * (1 - t[2] / t[i]):.1f}%")

        def triple(field):
            return " / ".join(f"{r[field]:.2f}" for r in (a, b, c))

        lines.append(
            f"| {row['cfg']} | {row['cores']} / {row['cores']} | {t[0]:.2f} | {t[1]:.2f} | {t[2]:.2f} | {savings[0]} | {savings[1]} | {triple('mean_cores')} | {triple('peak_gib')} |"
        )
    lines += [
        "",
        "## Cases and native outputs",
        "",
        "Counts below compare stock with the prototype and the port, respectively. A case difference includes the full sequence of pending and final reports. Output archives include both normalized recording payloads and the retained fixture changes. Timings with any workload differences need to be interpreted alongside those differences.",
        "",
        "| Build and cores | Unique cases, stock / prototype / port | Failed, stock / prototype / port | Different case histories, prototype / port | Different programs, prototype / port | Matching recordings, prototype / port (stock total) | Survivors at grace, stock / prototype / port |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        runs = [row["runs"][s] for s in SIDES]
        a, b = [row["comparisons"]["stock-vs-" + s] for s in SIDES[1:]]
        name = f"{row['cfg'].lower()}-{row['cores']}c-{row['cores']}s.json"
        lines.append(
            f"| [{row['cfg']} {row['cores']}]({name}) | "
            + " / ".join(str(r["cases"]["unique"]) for r in runs)
            + " | "
            + " / ".join(str(r["cases"]["final_counts"].get("fail", 0)) for r in runs)
            + f" | {a['case_differences']} / {b['case_differences']} | {len(a['different_products'])} / {len(b['different_products'])} | "
            + f"{a['matched_sessions']} / {b['matched_sessions']} ({a['stock_sessions']}) | "
            + " / ".join(str(r["grace"]) for r in runs)
            + " |"
        )
    lines += [
        "",
        "## Native work performed",
        "",
        "Two identical final failures can have different retry histories. Each RPC comparison preserves the native method, "
        "attempt number and transport replay number in order within a case. Stock's own console identifies the file retry decision.",
        "",
        "| Build and cores | Stock file retry decision | Native calls, prototype / port | Cases with different call sequences | Files issuing a second attempt, prototype / port |",
        "|---|---|---:|---:|---:|",
    ]
    for row in rows:
        a, b, c = [row["runs"][s] for s in SIDES]
        action = " ".join(a["stock_file_retry_message"]) or "No file retry announcement"
        lines.append(
            f"| {row['cfg']} {row['cores']} | {action} | {b['native_requests']:,} / {c['native_requests']:,} | "
            f"{row['changed_native_sequences']} | {len(b['native_file_retry_cases'])} / {len(c['native_file_retry_cases'])} |"
        )
    lines += [
        "",
        "## Process supervision and GPU activity",
        "",
        "The stock column counts native RPC diagnostic lines, including replies that timed out while the worker was alive. "
        "The scheduled runners record supervisor events directly. Their evidence files identify each affected case. "
        "GPU values are device-wide NVML samples for the RTX 4090. They include other GPU clients and cannot identify why a particular worker waited.",
        "",
        "| Build and cores | Stock RPC diagnostics | Supervisor faults, prototype / port | Processes after cleanup, stock / prototype / port | Median GPU busy, stock / prototype / port | Peak GPU busy, stock / prototype / port |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        runs = [row["runs"][s] for s in SIDES]
        stock, prototype, ported = runs
        cells = [
            f"{row['cfg']} {row['cores']}",
            str(len(stock["stock_rpc_diagnostics"])),
            f"{len(prototype['faults'])} / {len(ported['faults'])}",
            " / ".join(str(r["remaining"]) for r in runs),
        ]
        for field in ("median_percent", "peak_percent"):
            cells.append(" / ".join(
                f"{r['gpu_busy'][field]:g}%" if r['gpu_busy'][field] is not None else "unavailable"
                for r in runs
            ))
        lines.append("| " + " | ".join(cells) + " |")
    if len(rows) == 10:
        lines += [
            "",
            "## Scaling from one physical core",
            "",
            "The observed elapsed-time ratio divides each implementation's one-core time by its time at the listed count. "
            "The ratio includes any differences in retries, failures and native work as concurrency changes. "
            "CPU utilization uses whole-tree CPU seconds divided by wall time and allocated physical cores. "
            "The workstation combines two core types at sixteen, so linear scaling from sixteen performance cores is a hypothetical reference.",
            "",
            "| Build | Cores | Observed elapsed-time ratio, stock / prototype / port | Allocated CPU used, stock / prototype / port |",
            "|---|---:|---:|---:|",
        ]
        one = {r["cfg"]: r["runs"] for r in rows if r["cores"] == 1}
        for row in rows:
            vals = row["runs"]
            speed = " / ".join(
                f"{one[row['cfg']][s]['wall_s'] / vals[s]['wall_s']:.2f}×" for s in SIDES
            )
            cpu = " / ".join(f"{100 * vals[s]['mean_cores'] / row['cores']:.1f}%" for s in SIDES)
            lines.append(f"| {row['cfg']} | {row['cores']} | {speed} | {cpu} |")
        for cfg in ("release", "debug"):
            lines += [
                "",
                f"![{cfg.capitalize()} default-suite core and worker utilization]({cfg}-utilization.png)",
            ]
    lines += [
        "",
        "[Physical CPU selection, binary identities and arm order](plan.json) · [Port design and patches](../stock-ports/README.md)",
        "",
    ]
    (dest / "measurements.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "builds", "corrected", "dest", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    args.dest.mkdir(exist_ok=True, parents=True)
    manifest = read(args.root / "plan.json")
    save(args.dest / "plan.json", manifest)
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment
    from output_audit import staged_blobs

    review = PROJECT / "tools/slang-test-cpp/review"
    producers = read(review / "outputs/default-control/single-writers.json")
    known = {
        (r["stream.bin"], r["index.bin"])
        for r in read(review / "outputs/generated-fixture/primary-replay-matches.json")[
            "examples"
        ].values()
    }
    tracked = {}
    while True:
        count = 0
        for row in manifest["plan"]:
            cfg, n = row["cfg"], row["cores"]
            probe = args.dest / f"{cfg.lower()}-{n}c-{n}s.json"
            if probe.exists():
                count += 1
                continue
            if not all(
                (p / "summary.json").exists() for p in directories(args.root, cfg, n).values()
            ):
                continue
            with local_experiment():
                if cfg not in tracked:
                    source = (
                        PROJECT.parent / "slang"
                        if cfg == "Release"
                        else args.corrected.parent / "ci-configurations/debug-fixture"
                    )
                    blobs = staged_blobs(source, BASE if cfg == "Release" else DEBUG_BASE, ".")
                    tracked[cfg] = {
                        k: v
                        for k, v in blobs.items()
                        if k != "external" and not k.startswith("external/")
                    }
                audit(
                    args.root,
                    args.builds,
                    args.dest,
                    manifest,
                    cfg,
                    n,
                    tracked[cfg],
                    producers,
                    known,
                )
                summarize(args.dest)
                print(f"Audited {cfg} {n} physical cores, {n} servers", flush=True)
            count += 1
        if not args.watch or count == len(manifest["plan"]):
            break
        time.sleep(20)


if __name__ == "__main__":
    main()
