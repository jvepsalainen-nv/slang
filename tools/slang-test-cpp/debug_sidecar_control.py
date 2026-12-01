"""Reproduce the native current-directory sidecar dependency with Release unit tests."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from isolation_controls import run
from ledger import ledger


CASES = ["slang-unit-test-tool/" + name + ".internal"
         for name in ("SlangcSeparateDebugInfoOutput", "SlangcCoverageManifestOutput")]


def execute(exe, fixture, dest, cases, slots, trial, env=None):
    observed = run(exe, fixture, dest, slots, cases, trial=trial, env=env)
    verdicts = ledger(dest)
    if set(verdicts) != set(cases) or any(row["final_reports"] != 1 for row in verdicts.values()):
        raise ValueError(f"Incomplete native case evidence in {dest}")
    admissions = {}
    for event in observed["records"]:
        if event["event"] == "admitted":
            admissions[event["group"]] = dict(start=event["us"], keys=event["reservations"])
        elif event["event"] == "group_done":
            admissions[event["group"]]["end"] = event["us"]
    return dict(command=observed["command"], exit=observed["exit"], admissions=admissions,
                cases={k: v["final"] for k, v in verdicts.items()}, evidence=dest.name)


def control(exe, dest, trial, repetitions, require_reservation):
    dest.mkdir(parents=True, exist_ok=False)
    rows = []
    for rep in range(repetitions):
        names = CASES[::-1] if rep % 2 else CASES
        for mode in ("serial-shared", "parallel-shared", "parallel-isolated"):
            directory = dest / f"{rep+1}-{mode}"
            if mode == "parallel-isolated":
                with ThreadPoolExecutor(2) as pool:
                    jobs = [pool.submit(execute, exe, directory / f"fixture{i}", directory / f"run{i}",
                                        [case], 1, trial) for i, case in enumerate(names)]
                    runs = [job.result() for job in jobs]
            else:
                slots = 1 if mode == "serial-shared" else 2
                runs = [execute(exe, directory / "fixture", directory / "run", names, slots, trial)]
            row = dict(repetition=rep+1, mode=mode, runs=runs)
            if trial and mode != "parallel-isolated":
                a, b = [runs[0]["admissions"][case] for case in names]
                row["overlap_us"] = max(0, min(a["end"], b["end"]) - max(a["start"], b["start"]))
            if require_reservation:
                for item in runs:
                    if item["exit"] or any(v != "pass" for v in item["cases"].values()):
                        raise ValueError(f"{directory} has a native failure")
                    for case in item["cases"]:
                        if "*.dbg.spv" not in item["admissions"][case]["keys"]:
                            raise ValueError(f"{case} ran without the shared sidecar reservation")
                if row.get("overlap_us", 0):
                    raise ValueError(f"{directory} overlapped two groups that share sidecars")
            rows.append(row)
    with exe.open("rb") as stream:
        identity = hashlib.file_digest(stream, "sha256").hexdigest()
    (dest/"summary.json").write_text(json.dumps(dict(executable_sha256=identity, rows=rows), indent=2))


def interleave(exe, dest, repetitions):
    from build_native_limit import clone_layout
    dest.mkdir(parents=True, exist_ok=False)
    original = exe.parent / "slangc.exe"
    sdk = clone_layout(exe.parent, dest / "sdk")
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output([vswhere, "-latest", "-products", "*", "-property", "installationPath"],
                                 text=True).strip()
    source = dest / "launcher.cpp"
    shutil.copyfile(Path(__file__).with_name("sidecar-interleave.cpp.in"), source)
    build = dest / "build.cmd"
    build.write_text(f'@call "{vs}/Common7/Tools/VsDevCmd.bat" -arch=x64 -host_arch=x64 >nul\n'
                     'if errorlevel 1 exit /b 1\ncl /nologo /O2 /MT /std:c++20 /EHsc /Felauncher.exe launcher.cpp\n')
    subprocess.run([os.environ["COMSPEC"], "/d", "/c", str(build)], cwd=dest, check=True)
    # Replace only the private layout entry. Other layouts reference the frozen binary.
    (dest / "launcher.exe").replace(sdk / "slangc.exe")
    rows = []
    for stock in (True, False):
        runner = sdk / ("slang-test.exe" if stock else exe.name)
        for rep in range(repetitions):
            output = dest / f"{runner.stem}-{rep+1}"
            markers = output / "markers"
            markers.mkdir(parents=True)
            names = CASES[::-1] if rep % 2 else CASES
            row = execute(runner, output / "fixture", output / "run", names, 2, not stock,
                          dict(os.environ, SLANG_TRIAL_REAL_COMPILER=str(original),
                               SLANG_TRIAL_SIDECAR_CONTROL=str(markers)))
            row["markers"] = {p.name:p.read_text().splitlines() for p in markers.iterdir()}
            row["repetition"] = rep + 1
            row["runner"] = runner.stem
            rows.append(row)
    hashes = {}
    for path in (original, sdk/"slangc.exe", sdk/"slang-test.exe", sdk/exe.name, sdk/"test-server.exe"):
        with path.open("rb") as stream:
            hashes[str(path)] = hashlib.file_digest(stream, "sha256").hexdigest()
    (dest/"summary.json").write_text(json.dumps(dict(binary_sha256=hashes, rows=rows), indent=2))
    verify_interleaving(dest)


def verify_interleaving(dest):
    results = json.loads((dest/"summary.json").read_bytes())
    issues = []
    runs = [(r["runner"], r["repetition"]) for r in results["rows"]]
    repetitions = {rep for _, rep in runs}
    expected_runs = {(name, rep) for name in ("slang-test", "slang-test-cpp") for rep in repetitions}
    if not runs or len(set(runs)) != len(runs) or set(runs) != expected_runs:
        issues.append("incomplete stock and prototype pairs")
    for row in results["rows"]:
        name = f"{row['runner']}-{row['repetition']}"
        markers = row["markers"]
        expected = ("reader-start", "writer-produced", "reader-return", "reader-checked")
        if not all(markers.get(key) for key in expected):
            issues.append(f"{name} missed a synchronization point")
            continue
        stamps = [list(map(int, markers[key][0].split())) for key in expected]
        if (stamps != sorted(stamps, key=lambda stamp: stamp[0]) or stamps[1][1] != 0
                or stamps[2][1] == 0 or not markers.get("writer-files")):
            issues.append(f"{name} did not hold a native sidecar across the reader's compile")
        if row["exit"] != 1 or row["cases"] != {CASES[0]: "fail", CASES[1]: "pass"}:
            issues.append(f"{name} did not reproduce the expected unit failure")
        log = (dest/name/row["evidence"]/"run.log").read_text(encoding="utf-8", errors="replace")
        if "_testSeparateDebugInfoStdoutWholeProgramFailsWithoutWritingSidecar(unitTestContext, true)" not in log:
            issues.append(f"{name} did not emit the original assertion")
    (dest/"verification.json").write_text(json.dumps(dict(runs=len(results["rows"]), issues=issues), indent=2))
    if issues:
        raise ValueError(issues)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("exe", "out", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--stock", action="store_true")
    parser.add_argument("--repetitions", type=int, default=6)
    parser.add_argument("--interleave", action="store_true",
                        help="force the native sidecar write between the reader's two directory snapshots")
    parser.add_argument("--require-reservation", action="store_true",
                        help="verify case outcomes and coordinator ownership in the corrected build")
    args = parser.parse_args()
    if args.require_reservation and (args.stock or args.interleave):
        parser.error("--require-reservation needs an unmodified compiler and a prototype coordinator")
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        if args.interleave:
            interleave(args.exe, args.out, args.repetitions)
        else:
            control(args.exe, args.out, not args.stock, args.repetitions, args.require_reservation)
