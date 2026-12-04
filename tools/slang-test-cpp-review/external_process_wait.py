"""Measure Windows external-compiler polling in a private copy of the four-patch Debug runner."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from archive_evidence import bundle, digest
from blocking_matrix import capture_programs
from ci_config_review import compare_programs
from ledger import ledger
from replay_trial_review import read, save
from trial_sampler import measure

CASES = (
    "tests/cpu-program/string-passing.slang",
    "tests/cpu-program/gfx-smoke.slang",
    "tests/interop/type-prelude.slang",
    "tests/cpp-compiler/cpp-compile.cpp",
)


def build(ports, output, frozen):
    build_dir = ports / "Debug" / "obj"
    source = ports / "Debug/src/source/core/slang-process-util.cpp"
    if digest(build_dir / "Debug/bin/slang-test.exe") != frozen:
        raise ValueError(
            "The original link inputs no longer correspond to the frozen port build"
        )
    ninja = re.search(
        r"^CMAKE_MAKE_PROGRAM:FILEPATH=(.+)$",
        (build_dir / "CMakeCache.txt").read_text(),
        re.M,
    )[1].strip()

    def command(target):
        return subprocess.check_output(
            [ninja, "-C", build_dir, "-t", "commands", "-s", target], text=True
        ).strip()

    def replace_once(text, old, new):
        if text.count(old) != 1:
            raise ValueError(f"Expected one occurrence of {old!r}")
        return text.replace(old, new)

    output.mkdir(exist_ok=True, parents=True)
    src = output / source.name
    content = source.read_text()
    content = replace_once(
        content,
        '#include "slang-process-util.h"',
        '#include "slang-process-util.h"\n#include <windows.h>\n#include <cstdio>\n#include <cstdlib>',
    )
    content = replace_once(
        content,
        "    while (!process->isTerminated())",
        """
    auto cpu100ns = []() -> unsigned long long {
        FILETIME created, exited, kernel, user;
        if (!GetThreadTimes(GetCurrentThread(), &created, &exited, &kernel, &user)) std::abort();
        return ((static_cast<unsigned long long>(kernel.dwHighDateTime) << 32) | kernel.dwLowDateTime)
             + ((static_cast<unsigned long long>(user.dwHighDateTime) << 32) | user.dwLowDateTime);
    };
    const bool timedWait = std::getenv("SLANG_TRIAL_EXTERNAL_WAIT") != nullptr;
    const auto initialCpu = cpu100ns();
    unsigned long long emptyPolls = 0;
    while (!process->isTerminated())""",
    )
    content = replace_once(
        content,
        "            Process::sleepCurrentThread(0);",
        "            ++emptyPolls;\n            if (timedWait) process->waitForTermination(1);\n"
        "            else Process::sleepCurrentThread(0);",
    )
    content = replace_once(
        content,
        "    // Read anything remaining",
        """
    std::fprintf(stderr, "external-child-wait tid=%lu empty=%llu cpu100ns=%llu\\n",
        GetCurrentThreadId(), emptyPolls, cpu100ns() - initialCpu);
    // Read anything remaining""",
    )
    exe = output / "slang-test.exe"
    manifest = output / "build.json"
    if manifest.exists():
        old = read(manifest)
        if (
            old["frozen"] != frozen
            or old["binary"] != digest(exe)
            or src.read_text(encoding="utf-8") != content
        ):
            raise ValueError(f"Different build inputs or binary at {output}")
        return exe
    src.write_text(content, encoding="utf-8")
    obj = output / "process-wait.obj"
    original_obj = r"source\core\CMakeFiles\core.dir\slang-process-util.cpp.obj"
    cc = command(original_obj)
    cc = replace_once(cc, "/Fo" + original_obj, f'/Fo"{obj}"')
    cc = replace_once(
        cc,
        r"/Fdsource\core\CMakeFiles\core.dir\core.pdb",
        f'/Fd"{output / "core.pdb"}"',
    )
    cc = cc.rsplit(" -c ", 1)[0] + f' /I"{source.parent}" -c "{src}"'
    link = command(r"Debug\bin\slang-test.exe")
    link = replace_once(
        link, r"--intdir=tools\CMakeFiles\slang-test.dir", f'--intdir="{output}"'
    )
    for opt, old, new in (
        ("out", r"Debug\bin\slang-test.exe", "slang-test.exe"),
        ("pdb", r"Debug\bin\slang-test.pdb", "slang-test.pdb"),
        ("implib", r"Debug\lib\slang-test.lib", "slang-test.lib"),
    ):
        link = replace_once(link, f"/{opt}:{old}", f'/{opt}:"{output / new}"')
    link = replace_once(link, " /out:", f' "{obj}" /out:')
    link = replace_once(link, " /INCREMENTAL ", " /INCREMENTAL:NO ")
    setup = (ports / "Debug/ported.cmd").read_text().splitlines()[1]
    script = output / "build.cmd"
    script.write_text(
        "\n".join(
            (
                "@echo off",
                setup,
                "if errorlevel 1 exit /b 1",
                cc,
                "if errorlevel 1 exit /b 1",
                link,
                "exit /b %errorlevel%",
                "",
            )
        )
    )
    with (output / "build.log").open("wb") as stream:
        subprocess.run(
            [os.environ["COMSPEC"], "/d", "/c", str(script)],
            cwd=build_dir,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
        )
    save(
        manifest,
        dict(
            frozen=frozen,
            binary=digest(exe),
            original_source=digest(source),
            diagnostic_source=digest(src),
        ),
    )
    return exe


def run(sweep, ports, corrected, harness):
    sys.path.insert(0, str(harness))
    from host_lock import local_experiment
    from stage import stage

    out = sweep.parent / "external-process-wait"
    source = corrected.parent / "ci-configurations/debug-fixture"
    base = sweep / "arms/debug-default-4c-4s-scheduled"
    protocol = read(base / "protocol.json")
    sdk = Path(protocol["command"][0]).parent
    products = set(read(base / "programs.json"))
    history = protocol["command"][
        protocol["command"].index("-test-schedule-history") + 1
    ]
    with local_experiment():
        if (
            subprocess.check_output(
                ["git", "-C", source, "rev-parse", "HEAD"], text=True
            ).strip()
            != protocol["revision"]
        ):
            raise ValueError("Different fixture revision")
        for name in ("slang-test.exe", "test-server.exe"):
            if digest(sdk / name) != protocol["runtime_binaries"][name]:
                raise ValueError(f"Different frozen binary: {name}")
        candidate = build(
            ports, out / "build", protocol["runtime_binaries"]["slang-test.exe"]
        )
        rows = []
        for i, mode in enumerate(
            ("frozen", "yield", "wait", "wait", "yield", "frozen"), 1
        ):
            arm = out / f"{i}-{mode}"
            arm.mkdir(exist_ok=True)
            if (arm / "result.json").exists():
                row = read(arm / "result.json")
                if mode != "frozen" and read(arm / "protocol.json")["runner"] != digest(
                    candidate
                ):
                    raise ValueError(f"Changed diagnostic binary at {arm}")
                rows.append(row)
                continue
            if (arm / "protocol.json").exists():
                raise RuntimeError(f"Inspect interrupted run at {arm}")
            scratch = Path(tempfile.mkdtemp(prefix="slang-child-wait-"))
            fixture = scratch / "suite"
            stage(source, fixture)
            private = scratch / "Debug/bin"
            shutil.copytree(
                sdk.parent, private.parent, ignore=shutil.ignore_patterns(*products)
            )
            if mode != "frozen":
                shutil.copyfile(candidate, private / "slang-test.exe")
            cmd = [
                str(private / "slang-test.exe"),
                "-use-test-server",
                "-server-count",
                "4",
                "-test-schedule-history",
                history,
                *CASES,
            ]
            save(
                arm / "protocol.json",
                dict(
                    command=cmd,
                    runner=digest(private / "slang-test.exe"),
                    worker=digest(private / "test-server.exe"),
                    mode=mode,
                    fixture=str(fixture),
                    mask=protocol["mask"],
                    revision=protocol["revision"],
                ),
            )
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("SLANG_TRIAL_", "SLANG_CPP_", "SLANG_FAULT_"))
            }
            env["SLANG_CPP_EVENTS"] = str(arm / "events.jsonl")
            if mode == "wait":
                env["SLANG_TRIAL_EXTERNAL_WAIT"] = "1"
            measure(
                fixture,
                arm / "run",
                cmd,
                affinity=int(protocol["mask"], 16),
                samples_enabled=True,
                deadline_s=600,
                env=env,
            )
            job = read(arm / "run.json")
            signals = {k: v["reports"] for k, v in ledger(arm).items()}
            if (
                set(signals) != {name + " (cpu)" for name in CASES}
                or any(v != ["pass"] for v in signals.values())
                or job["exit_code"]
                or job.get("supervisor_intervention")
                or job["surviving_descendants"]
                or job["remaining_after_cleanup"]
                or job["verified_tree_empty_s"] is None
                or job["job_affinity_mask"] != protocol["mask"]
            ):
                raise ValueError(
                    f"Unmatched compiler cases or unsuccessful cleanup at {arm}: {signals}"
                )
            capture_programs(arm, products)
            retained = sorted(read(arm / "programs.json"))
            if retained != ["gfx-smoke.exe", "string-passing.exe", "type-prelude.exe"]:
                raise ValueError(f"Missing native test binary at {arm}: {retained}")
            outputs = {
                str(p.relative_to(fixture)).replace("\\", "/"): digest(p)
                for name in CASES
                for p in (fixture / name).parent.glob(Path(name).name + "*.actual*")
                if p.is_file()
            }
            calls = [
                tuple(map(int, m))
                for m in re.findall(
                    r"external-child-wait tid=\d+ empty=(\d+) cpu100ns=(\d+)",
                    (arm / "run.log").read_text(encoding="utf-8", errors="replace"),
                )
            ]
            if bool(calls) != (mode != "frozen") or set(outputs) != {
                name + ".actual" for name in CASES
            }:
                raise ValueError(f"Missing wait measurements or outputs at {arm}")
            for name in outputs:
                target = arm / "outputs" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(fixture / name, target)
            row = dict(
                arm=arm.name,
                mode=mode,
                wall_s=job["parent_wall_s"],
                parent_cpu_s=job["parent_cpu_s"],
                tree_cpu_s=job["tree_user_cpu_s"] + job["tree_kernel_cpu_s"],
                wait_calls=len(calls),
                empty_polls=sum(n for n, _ in calls),
                wait_loop_cpu_s=sum(t for _, t in calls) / 1e7,
                outputs=outputs,
                signals=signals,
                programs=retained,
            )
            if rows:
                programs = compare_programs(out / rows[0]["arm"], arm)
                row["changed_programs"] = [
                    p["name"] for p in programs["changed"] if not p["equivalent"]
                ]
                if row["changed_programs"] or row["outputs"] != rows[0]["outputs"]:
                    raise ValueError(
                        f"Changed compiler products or outputs at {arm}: {row}"
                    )
            save(arm / "result.json", row)
            rows.append(row)
            print(
                arm.name,
                row["wall_s"],
                row["parent_cpu_s"],
                row["wait_loop_cpu_s"],
                flush=True,
            )
        files = [
            p for row in rows for p in (out / row["arm"]).rglob("*") if p.is_file()
        ]
        files += [
            out / "build" / s
            for s in ("build.cmd", "build.log", "build.json", "slang-process-util.cpp")
        ]
        archive = bundle(out / "native-controls.zip", files, out)
        save(
            out / "results.json",
            dict(
                runs=rows,
                archive=archive,
                frozen=protocol["runtime_binaries"]["slang-test.exe"],
                instrumented=digest(candidate),
            ),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sweep", "ports", "corrected", "harness"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    run(
        a.sweep.resolve(), a.ports.resolve(), a.corrected.resolve(), a.harness.resolve()
    )
