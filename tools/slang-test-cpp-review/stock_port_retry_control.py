"""Compare the deliberate 17-file retry boundary with the frozen independent executable."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import os

from archive_evidence import digest
from ledger import ledger
from replay_trial_review import read, save
from strong_scaling import native_method_sequences


def run(root, corrected, cfg):
    base = root / "controls" / cfg
    out = base / "frozen-prototype-retry"
    if (out / "result.json").exists():
        return
    original = corrected / (
        "Debug/build/Debug/bin" if cfg == "Debug" else "fixed/build/Release/bin"
    )
    exe = original / "slang-test-cpp.exe"
    out.mkdir(exist_ok=True)
    fx = out / "suite"
    shutil.copytree(base / "retry-fixture", fx)
    cmd = [
        str(exe),
        "-use-test-server",
        "-server-count",
        "2",
        "-skip-api-detection",
        "--cpp-events",
        str(out / "events.jsonl"),
        "tests/",
    ]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SLANG_CPP_", "SLANG_FAULT_"))}
    with (out / "run.log").open("wb") as stream:
        rc = subprocess.run(
            cmd, cwd=fx, stdout=stream, stderr=subprocess.STDOUT, env=env, timeout=160
        ).returncode
    rows = ledger(out)
    reference = read(base / "retry-results.json")[0]["reports"]
    reports = {k: v["reports"] for k, v in rows.items()}
    if len(reports) != 17 or reports != reference or rc != 1:
        raise ValueError(f"{cfg} frozen and stock retry verdicts differ")
    method_counts = {}
    for name, arm in (("independent", out), ("port", base / "retry-scheduled")):
        methods = native_method_sequences(arm)
        method_counts[name] = {
            case: sum(1 for _, attempt, _ in seq if attempt == 2) for case, seq in methods.items()
        }
        if set(method_counts[name]) != set(rows):
            raise ValueError((name, methods.keys(), rows.keys()))
    if any(method_counts["independent"].values()) or sum(
        v > 0 for v in method_counts["port"].values()
    ) != (17 if cfg == "Debug" else 0):
        raise ValueError(f"Different retry policy than source at {cfg}: {method_counts}")
    save(
        out / "result.json",
        dict(
            config=cfg,
            command=cmd,
            runner_sha256=digest(exe),
            exit=rc,
            reports_match_stock=True,
            second_attempt_requests=method_counts,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "corrected", "harness"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    a = p.parse_args()
    sys.path.insert(0, str(a.harness))
    from host_lock import local_experiment

    with local_experiment():
        for cfg in ("Release", "Debug"):
            run(a.root, a.corrected, cfg)
