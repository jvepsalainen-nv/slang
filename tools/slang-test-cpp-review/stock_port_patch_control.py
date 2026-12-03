"""Check the exact portable diffs, then link and exercise stock slang-test with the scheduler on and off."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from archive_evidence import digest
from replay_trial_review import read, save


def command(args, cwd=None, **options):
    return subprocess.check_output(args, cwd=cwd, **options)


def check(stock, patches, builds, corrected, dest):
    series = read(patches / "series.json")
    if command(["git", "rev-parse", "HEAD"], cwd=stock, text=True).strip() != series["base"]:
        raise ValueError("Portable patches require the pinned stock revision")
    dest.mkdir(parents=True, exist_ok=True)
    tree = builds / "Release/src"
    obj = builds / "Release/obj"
    paths = sorted({path for patch in series["series"] for path in patch["paths"]})
    with tempfile.TemporaryDirectory() as tmp:
        clean = Path(tmp)
        tracked = set(
            command(
                ["git", "ls-tree", "-r", "--name-only", series["base"], "--", *paths],
                cwd=stock,
                text=True,
            ).splitlines()
        )
        for name in tracked:
            path = clean / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(command(["git", "show", series["base"] + ":" + name], cwd=stock))
        for record in series["series"]:
            patch = patches / record["patch"]
            if digest(patch) != record["sha256"]:
                raise ValueError(f"Different patch: {patch}")
            command(["git", "apply", "--no-index", "--check", patch], cwd=clean)
            command(["git", "apply", "--no-index", patch], cwd=clean)
        hashes = {}
        for name in paths:
            expected = (clean / name).read_bytes().replace(b"\r\n", b"\n")
            if name == "tools/CMakeLists.txt":
                # Only the standalone review executable is absent from the portable export.
                (tree / name).write_bytes(expected)
            if (tree / name).read_bytes().replace(b"\r\n", b"\n") != expected:
                raise ValueError(f"Measured stock source differs from the patch export: {name}")
            hashes[name] = digest(clean / name)
    prior = (builds / "Release/ported.cmd").read_text().splitlines()
    results = []
    for mode in ("ON", "OFF"):
        out = dest / mode
        out.mkdir(exist_ok=True)
        cmdfile = out / "build.cmd"
        args = "\n".join(prior).replace("SCHEDULER=ON", "SCHEDULER=" + mode)
        cmdfile.write_text(
            args.replace("--target slang-test ", "--target slang-test test-server ") + "\n"
        )
        with (out / "build.log").open("w") as log:
            subprocess.run(
                [os.environ["COMSPEC"], "/d", "/c", str(cmdfile)],
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
        entries = read(obj / "compile_commands.json")
        native = [
            c["file"]
            for c in entries
            if "slang-test-cpp/" in c["file"].replace("\\", "/")
            and "slang-test.dir" in c["command"].replace("\\", "/")
        ]
        if len(native) != (7 if mode == "ON" else 0):
            raise ValueError(f"Unexpected stock target sources in {mode}: {native}")
        sdk = out / "Release/bin"
        shutil.copytree(corrected / "fixed/stock/Release", sdk.parent, dirs_exist_ok=True)
        for name in ("slang-test.exe", "test-server.exe"):
            shutil.copyfile(obj / "Release/bin" / name, sdk / name)
        case = "slang-unit-test-tool/utf8Decode.internal"
        fx = out / "suite"
        (fx / "tests").mkdir(parents=True, exist_ok=True)
        for flags, success in (
            ([], True),
            (["-blocking-test-server-input"], True),
            (["-dependency-safe-schedule"], mode == "ON"),
        ):
            name = flags[0].lstrip("-") if flags else "default"
            argv = [
                str(sdk / "slang-test.exe"),
                "-use-test-server",
                "-server-count",
                "2",
                "-skip-api-detection",
                *flags,
                case,
            ]
            proc = subprocess.run(argv, cwd=fx, capture_output=True, timeout=60)
            data = proc.stdout + proc.stderr
            (out / (name + ".log")).write_bytes(data)
            if success:
                if proc.returncode != 0 or f"passed test: '{case}'".encode() not in data:
                    raise ValueError((mode, name, proc.returncode, data[-1000:]))
            elif (
                proc.returncode == 0
                or b"-dependency-safe-schedule" not in data
                or b"passed test:" in data
            ):
                raise ValueError((mode, name, "feature-off option was accepted", data[-1000:]))
            results.append(
                dict(
                    feature=mode,
                    invocation=name,
                    exit=proc.returncode,
                    positive=success,
                    scheduler_sources=native,
                    runner=digest(sdk / "slang-test.exe"),
                    worker=digest(sdk / "test-server.exe"),
                )
            )
    save(dest / "results.json", dict(base=series["base"], patched_files=hashes, tests=results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stock", "patches", "builds", "corrected", "dest", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment

    with local_experiment():
        check(args.stock, args.patches, args.builds, args.corrected, args.dest)
