"""Verify burst output, early stderr closure, final stdout and child exit codes through slang-test."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile

from archive_evidence import bundle, digest
from ledger import ledger
from replay_trial_review import read, save
from trial_sampler import measure

BURST = """// TEST:CPP_COMPILER_EXECUTE:
#include <cstdio>
#include <cstring>
#include <windows.h>
int main()
{
    char block[8192];
    for (int i = 0; i < 64; ++i)
    {
        std::memset(block, 'a' + i % 26, sizeof(block));
        std::fprintf(stdout, "out%02d:", i);
        std::fwrite(block, 1, sizeof(block), stdout);
        std::fputc('\\n', stdout);
        std::fflush(stdout);
        std::memset(block, 'A' + i % 26, sizeof(block));
        std::fprintf(stderr, "err%02d:", i);
        std::fwrite(block, 1, sizeof(block), stderr);
        std::fputc('\\n', stderr);
        std::fflush(stderr);
    }
    std::fputs("stderr-end\\n", stderr);
    std::fclose(stderr);
    Sleep(30);
    std::fputs("stdout-end\\n", stdout);
    return 17;
}
"""
SILENT = "// TEST:CPP_COMPILER_EXECUTE:\nint main() { return 23; }\n"


def expected(code, error="", output=""):
    return f"result code = {code}\nstandard error = {{\n{error}}}\nstandard output = {{\n{output}}}\n".encode()


def run(sweep, harness):
    sys.path.insert(0, str(harness))
    from host_lock import local_experiment
    from stage import stage

    parent = sweep.parent / "external-process-wait"
    root = parent / "output-control"
    base = read(sweep / "arms/debug-default-4c-4s-scheduled/protocol.json")
    sdk = Path(base["command"][0]).parent
    source = sweep.parent / "ci-configurations/debug-fixture"
    candidate = parent / "build/slang-test.exe"
    out = (
        "".join(f"out{i:02}:" + chr(97 + i % 26) * 8192 + "\n" for i in range(64))
        + "stdout-end\n"
    )
    err = (
        "".join(f"err{i:02}:" + chr(65 + i % 26) * 8192 + "\n" for i in range(64))
        + "stderr-end\n"
    )
    burst = expected(17, err, out)
    observed = {"burst": burst, "silent": expected(23)}
    with local_experiment():
        if digest(candidate) != read(parent / "results.json")["instrumented"]:
            raise ValueError("Different timed-wait binary")
        rows = []
        for mode in ("frozen", "yield", "wait"):
            arm = root / mode
            arm.mkdir(parents=True, exist_ok=True)
            if (arm / "result.json").exists():
                rows.append(read(arm / "result.json"))
                continue
            if (arm / "protocol.json").exists():
                raise RuntimeError(f"Inspect interrupted output control at {arm}")
            scratch = Path(tempfile.mkdtemp(prefix="slang-output-wait-"))
            fixture = scratch / "suite"
            stage(source, fixture)
            private = scratch / "Debug/bin"
            shutil.copytree(sdk.parent, private.parent)
            if mode != "frozen":
                shutil.copyfile(candidate, private / "slang-test.exe")
            directory = fixture / "tests/external-wait-output-control"
            directory.mkdir()
            for name, content, want in (
                ("burst", BURST, burst),
                ("silent", SILENT, expected(0)),
            ):
                (directory / (name + ".cpp")).write_text(content, encoding="utf-8")
                (directory / (name + ".cpp.expected")).write_bytes(want)
            group = directory.relative_to(fixture).as_posix()
            cmd = [
                str(private / "slang-test.exe"),
                "-use-test-server",
                "-server-count",
                "1",
                "-dependency-safe-schedule",
                group + "/",
            ]
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("SLANG_TRIAL_", "SLANG_CPP_", "SLANG_FAULT_"))
            }
            env["SLANG_CPP_EVENTS"] = str(arm / "events.jsonl")
            if mode == "wait":
                env["SLANG_TRIAL_EXTERNAL_WAIT"] = "1"
            save(
                arm / "protocol.json",
                dict(
                    command=cmd,
                    runner=digest(private / "slang-test.exe"),
                    mode=mode,
                    revision=base["revision"],
                    mask=base["mask"],
                    fixture=str(fixture),
                ),
            )
            measure(
                fixture,
                arm / "run",
                cmd,
                affinity=int(base["mask"], 16),
                samples_enabled=False,
                deadline_s=300,
                env=env,
            )
            job = read(arm / "run.json")
            if (
                job["exit_code"] != 1
                or job.get("supervisor_intervention")
                or job["surviving_descendants"]
                or job["remaining_after_cleanup"]
                or job["verified_tree_empty_s"] is None
                or job["job_affinity_mask"] != base["mask"]
            ):
                raise ValueError(f"Unexpected suite exit or survivors at {arm}")
            signals = ledger(arm)
            ids = {n: f"{group}/{n}.cpp (cpu)" for n in observed}
            if (
                set(signals) != set(ids.values())
                or signals[ids["burst"]]["reports"] != ["pass"]
                or (
                    signals[ids["silent"]]["first"],
                    signals[ids["silent"]]["final"],
                    signals[ids["silent"]]["final_reports"],
                )
                != ("fail", "fail", 1)
            ):
                raise ValueError(
                    f"Expected a passing burst and an explicit failing exit-code check: {signals}"
                )
            products = {}
            for name, want in observed.items():
                actual = (
                    (directory / (name + ".cpp.actual"))
                    .read_bytes()
                    .replace(b"\r\n", b"\n")
                )
                if actual != want:
                    raise ValueError(
                        f"Different stream content or child status for {name} in {arm}"
                    )
                (arm / (name + ".actual")).write_bytes(actual)
                products[name] = dict(
                    bytes=len(actual), sha256=hashlib.sha256(actual).hexdigest()
                )
            history = {k: v["reports"] for k, v in signals.items()}
            if rows and history != rows[0]["history"]:
                raise ValueError(f"Different retry history in {arm}")
            row = dict(
                mode=mode,
                history=history,
                outputs=products,
                suite_exit=job["exit_code"],
                survivors=job["surviving_descendants"],
                stdout_bytes=len(out),
                stderr_bytes=len(err),
            )
            save(arm / "result.json", row)
            rows.append(row)
            print(mode, history, flush=True)
        archive = bundle(
            parent / "output-control.zip",
            [p for p in root.rglob("*") if p.is_file()],
            root,
        )
        save(parent / "output-control.json", dict(runs=rows, archive=archive))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweep", type=Path)
    parser.add_argument("harness", type=Path)
    args = parser.parse_args()
    run(args.sweep.resolve(), args.harness.resolve())
