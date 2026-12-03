"""Exercise stock and opt-in driver modes, the Debug retry limit, isolation and worker failure handling."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import faults
import isolation_controls
import source_read_control
from ledger import ledger
from replay_trial_review import read, save


def test_retry_limit(exe, stock, base, cfg):
    inputs = base / "retry-fixture"
    (inputs / "tests").mkdir(parents=True)
    names = [f"tests/failure-{i:02}.slang" for i in range(17)]
    for name in names:
        (inputs / name).write_text(isolation_controls.WRONG)
    rows = []
    for mode, binary, opts in (
        ("stock", stock, []),
        ("buffer", exe, []),
        ("blocking", exe, ["-blocking-test-server-input"]),
        ("scheduled", exe, ["-dependency-safe-schedule"]),
    ):
        out = base / ("retry-" + mode)
        out.mkdir()
        copy = out / "suite"
        shutil.copytree(inputs, copy)
        command = [
            str(binary),
            "-use-test-server",
            "-server-count",
            "2",
            "-skip-api-detection",
            *opts,
            "tests/",
        ]
        env = dict(os.environ)
        if mode == "scheduled":
            env["SLANG_CPP_EVENTS"] = str(out / "events.jsonl")
        with (out / "run.log").open("wb") as stream:
            rc = subprocess.run(
                command, cwd=copy, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=160
            ).returncode
        signals = ledger(out)
        if (
            rc != 1
            or set(signals) != set(names)
            or any(row["final"] != "fail" or row["final_reports"] != 1 for row in signals.values())
        ):
            raise ValueError(f"{cfg} {mode} did not retain all 17 failures")
        text = (out / "run.log").read_text(encoding="utf-8", errors="replace")
        if mode == "scheduled":
            import json

            retries = {
                e["case"]
                for e in map(json.loads, (out / "events.jsonl").read_text().splitlines())
                if e["event"] == "dispatch" and e["attempt"] == 2
            }
            if retries != (set(names) if cfg == "Debug" else set()):
                raise ValueError((cfg, mode, retries))
        else:
            if ("Retrying 17 failed tests" in text) != (cfg == "Debug"):
                raise ValueError((cfg, mode, "wrong retry limit"))
        rows.append(dict(mode=mode, exit=rc, reports={k: v["reports"] for k, v in signals.items()}))
    if any(row["reports"] != rows[0]["reports"] for row in rows):
        raise ValueError("Stock and port emitted different histories in retry control")
    save(base / "retry-results.json", rows)


def run(root, corrected, cfg):
    base = root / "controls" / cfg
    if (base / "completed.json").exists():
        return
    base.mkdir(parents=True, exist_ok=True)
    original = corrected / (
        "Debug/stock/Debug/bin" if cfg == "Debug" else "fixed/stock/Release/bin"
    )
    worker = (
        corrected
        / ("Debug/build/Debug/bin" if cfg == "Debug" else "fixed/build/Release/bin")
        / "test-server.exe"
    )
    sdk = base / cfg / "bin"
    if not sdk.exists():
        shutil.copytree(original.parent, sdk.parent)
    exe = sdk / "slang-test.exe"
    shutil.copyfile(root / cfg / "ported/slang-test.exe", exe)
    shutil.copyfile(worker, sdk / worker.name)
    if not (base / "retry-results.json").is_file():
        test_retry_limit(exe, original / exe.name, base, cfg)
    records = []
    for mode, extra in (
        ("default", []),
        ("blocking", ["-blocking-test-server-input"]),
        ("scheduled", ["-dependency-safe-schedule"]),
    ):
        for name in (
            "utf8Decode",
            "ValidateWithDownstreamCompiler",
            "obfuscationWithSeparateDebug",
        ):
            case = "slang-unit-test-tool/" + name + ".internal"
            out = base / (mode + "-" + name)
            out.mkdir(exist_ok=True)
            env = dict(os.environ, SLANG_CPP_EVENTS=str(out / "events.jsonl"))
            command = [
                str(exe),
                "-use-test-server",
                "-server-count",
                "2",
                "-skip-api-detection",
                *extra,
                case,
            ]
            fx = out / "suite"
            (fx / "tests").mkdir(parents=True, exist_ok=True)
            proc = subprocess.run(command, cwd=fx, env=env, capture_output=True, timeout=120)
            (out / "run.log").write_bytes(proc.stdout + proc.stderr)
            rows = ledger(out)
            if (
                set(rows) != {case}
                or rows[case]["reports"] != ["pass"]
                or proc.returncode
                or (out / "events.jsonl").exists() != (mode == "scheduled")
            ):
                raise ValueError((cfg, mode, case, proc.returncode, rows))
            records.append(dict(mode=mode, case=case, exit=proc.returncode))
    if cfg == "Release":
        if not (base / "source-reads/summary.json").is_file():
            source_read_control.check(exe, base / "source-reads", stock_scheduler=True)
        if not (base / "rollback/summary.json").is_file():
            target = base / "rollback"
            target.mkdir(exist_ok=True)
            save(
                target / "summary.json",
                isolation_controls.other_controls(
                    exe, original / exe.name, target, stock_scheduler=True
                ),
            )
        if not (base / "replay-isolation/summary.json").is_file():
            target = base / "replay-isolation"
            target.mkdir(exist_ok=True)
            save(
                target / "summary.json",
                isolation_controls.replay(exe, target, 3, stock_scheduler=True),
            )
        target = base / "faults"
        if not (target / "summary.json").is_file():
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    Path(faults.__file__),
                    exe,
                    target,
                    "--stock-scheduler",
                    "--modes",
                    *faults.MODES,
                    *faults.RESULT_PAIR_MODES,
                    *faults.DIRECT_STDERR_MODES,
                ],
                check=True,
            )
        fault_rows = read(target / "summary.json")
        if len(fault_rows) != 87 or any(r["errors"] or r["survivors"] for r in fault_rows):
            raise ValueError("Fault test failure")
    save(base / "completed.json", records)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("out", "corrected", "harness"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--cfg", choices=("Release", "Debug"), required=True)
    a = p.parse_args()
    sys.path.insert(0, str(a.harness))
    from host_lock import local_experiment

    while not (a.out / a.cfg / "binaries.json").exists():
        time.sleep(3)
    with local_experiment():
        run(a.out, a.corrected, a.cfg)
