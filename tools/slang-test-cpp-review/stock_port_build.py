"""Build stock slang-test with independently selectable transport and scheduling ports on Windows."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from archive_evidence import digest

PROJECT = Path(__file__).resolve().parents[2]
BASE = "783706505ad5635cde24d2f59e6f393bc52d4e95"
PATCHES = PROJECT / "tools/slang-test-cpp/review/stock-ports/patches"
DEBUG_BASE = "d1e043f56df51cbc5b8d574eaf590c74e8326f26"


def build(out, corrected, cfg, stage):
    tree = out / cfg / "src"
    obj = out / cfg / "obj"
    target = out / cfg
    target.mkdir(parents=True, exist_ok=True)
    source = (
        PROJECT.parent / "slang"
        if cfg == "Release"
        else corrected.parent / "ci-configurations/debug-fixture"
    )
    revision = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    if revision != (BASE if cfg == "Release" else DEBUG_BASE):
        raise ValueError(f"Different {cfg} source revision: {revision}")
    series = json.loads((PATCHES / "series.json").read_bytes())
    if not tree.exists():
        stage(source, tree)
        diffs = []
        for record in series["series"]:
            patch = PATCHES / record["patch"]
            if digest(patch) != record["sha256"]:
                raise ValueError(f"Different patch: {patch}")
            subprocess.run(["git", "apply", "--no-index", str(patch)], cwd=tree, check=True)
            diffs.append(patch.read_bytes())
        (target / "driver.patch").write_bytes(b"".join(diffs))
    elif not (target / "driver.patch").exists():
        raise ValueError(f"Incomplete source staging at {tree}")
    prior = (corrected / cfg / "build.cmd").read_text().splitlines()
    # Reuse the exact toolchain/SDK/CRT/version configuration of the corrected CI experiment.
    configure = next(line for line in prior if line.startswith("cmake -G "))
    configure = configure.replace(str(corrected / cfg / "src"), str(tree)).replace(
        str(corrected / cfg / "obj"), str(obj)
    )
    if str(tree) not in configure or str(obj) not in configure:
        raise ValueError("Pinned build recipe paths do not match")
    stream = "source/core/slang-stream.cpp"
    control = subprocess.check_output(["git", "-C", str(PROJECT), "show", BASE + ":" + stream])
    ported = subprocess.check_output(
        ["git", "-C", str(PROJECT), "show", series["source_commit"] + ":" + stream]
    )
    manifest = {}
    for mode, body in (("matched-control", control), ("ported", ported)):
        dest = target / mode / "slang-test.exe"
        if not dest.exists():
            (tree / stream).write_bytes(body)
            path = target / (mode + ".cmd")
            path.write_text(
                "\n".join(
                    [
                        "@echo off",
                        prior[1],
                        "if errorlevel 1 exit /b 1",
                        configure + " -DSLANG_ENABLE_EXPERIMENTAL_TEST_SCHEDULER=ON",
                        "if errorlevel 1 exit /b 1",
                        subprocess.list2cmdline(
                            [
                                "cmake",
                                "--build",
                                str(obj),
                                "--target",
                                "slang-test",
                                "--parallel",
                                "12",
                            ]
                        ),
                        "exit /b %errorlevel%",
                    ]
                )
                + "\n"
            )
            with (target / (mode + ".log")).open("w") as log:
                subprocess.run(
                    [os.environ["COMSPEC"], "/d", "/c", str(path)],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=True,
                )
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(obj / cfg / "bin/slang-test.exe", dest)
        manifest[mode] = digest(dest)
    (target / "binaries.json").write_text(json.dumps(manifest, indent=2))
    print(cfg, manifest, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("out", "corrected", "harness"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument(
        "--configs", nargs="+", choices=("Release", "Debug"), default=("Release", "Debug")
    )
    a = p.parse_args()
    sys.path.insert(0, str(a.harness))
    from host_lock import local_experiment
    from stage import stage

    for cfg in a.configs:
        with local_experiment():
            build(a.out, a.corrected, cfg, stage)
