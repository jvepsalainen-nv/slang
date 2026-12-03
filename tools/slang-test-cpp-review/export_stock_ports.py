"""Export four independently reviewable stock patches and apply-check them against the pinned baseline."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

PROJECT = Path(__file__).resolve().parents[2]
BASE = "783706505ad5635cde24d2f59e6f393bc52d4e95"
PIPE_COMMIT = "ca90675c2"
PORT_COMMIT = "203b39c74"


def export(destination):
    destination.mkdir(exist_ok=True, parents=True)
    entries = subprocess.check_output(
        [
            "git",
            "-C",
            str(PROJECT),
            "ls-tree",
            "--name-only",
            PORT_COMMIT + ":tools/slang-test-cpp",
        ],
        text=True,
    ).splitlines()
    native = [
        "tools/slang-test-cpp/" + name for name in entries if Path(name).suffix in (".h", ".cpp")
    ]
    parser = ["tools/slang-test/options.cpp", "tools/slang-test/options.h"]
    series = [
        (
            "01-framed-diagnostics-and-replay",
            PORT_COMMIT,
            [
                "source/slang/slang-emit.cpp",
                "source/slang-record-replay/replay-context.cpp",
                "tools/slang-unit-test/unit-test-obfuscation-with-debug.cpp",
            ],
        ),
        ("02-buffered-pipe-growth", PORT_COMMIT, ["source/core/slang-stream.cpp"]),
        (
            "03-blocking-worker-input",
            PIPE_COMMIT,
            [
                *parser,
                "tools/slang-test/test-context.cpp",
                "tools/test-server/test-server-main.cpp",
            ],
        ),
        (
            "04-optional-stock-scheduler",
            PORT_COMMIT,
            [
                *parser,
                "tools/CMakeLists.txt",
                "tools/slang-test/slang-test-main.cpp",
                "tools/slang-test/test-reporter.h",
                "tools/slang-test/test-reporter.cpp",
                *sorted(native),
            ],
        ),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))

        def git(*args, input=None):
            return subprocess.check_output(["git", "-C", str(PROJECT), *args], input=input, env=env)

        git("read-tree", BASE)
        before = BASE
        records = []
        for name, rev, paths in series:
            for path in paths:
                blob = git("rev-parse", rev + ":" + path).decode().strip()
                if path == "tools/CMakeLists.txt":
                    # The stock-only patch needs the integrated target, with no second runner executable.
                    cmake = git("cat-file", "blob", blob).decode()
                    start = cmake.index("        slang_add_target(\n            slang-test-cpp\n")
                    stop = cmake.index("    endif()\n", start)
                    blob = (
                        git(
                            "hash-object",
                            "-w",
                            "--stdin",
                            input=(cmake[:start] + cmake[stop:]).encode(),
                        )
                        .decode()
                        .strip()
                    )
                git("update-index", "--add", "--cacheinfo", "100644", blob, path)
            patch = git("diff", "--cached", "--binary", before)
            (destination / (name + ".patch")).write_bytes(patch)
            before = git("write-tree").decode().strip()
            records.append(
                dict(
                    patch=name + ".patch",
                    sha256=hashlib.sha256(patch).hexdigest(),
                    expected_tree=before,
                    paths=sorted(paths),
                )
            )
        git("read-tree", BASE)
        for row in records:
            patch = destination / row["patch"]
            git("apply", "--cached", "--check", str(patch))
            git("apply", "--cached", "--whitespace=nowarn", str(patch))
            if git("write-tree").decode().strip() != row["expected_tree"]:
                raise RuntimeError(f"Different content after {patch}")
        (destination / "series.json").write_text(
            json.dumps(
                dict(
                    base=BASE,
                    source_commit=git("rev-parse", PORT_COMMIT).decode().strip(),
                    series=records,
                ),
                indent=2,
            )
            + "\n"
        )
    print("Verified four stock patches", before)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=lambda s: Path(s).resolve())
    export(p.parse_args().destination)
