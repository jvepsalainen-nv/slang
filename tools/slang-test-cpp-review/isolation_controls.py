"""Run native replay-directory controls, stale-output injections and a stock rollback on one fixture."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

UNITS = ["slang-unit-test-tool/replayContext" + s + ".internal"
         for s in ("MirrorFileCreation", "LoadLatestReplay", "FindLatestFolder")]
UTF8 = "slang-unit-test-tool/utf8Decode.internal"
WRONG = """//TEST:SIMPLE(filecheck=CHECK): -target spirv-assembly -entry main -stage compute
// CHECK: THIS_LITERAL_CAN_NEVER_BE_IN_SPIRV
[numthreads(1,1,1)]
void main() {}
"""


def run(exe, cwd, out, slots, cases, trial=True, extra=(), env=None, stock_scheduler=False):
    (cwd / "tests").mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True)
    trace = out / "events.jsonl"
    command = [str(exe), "-use-test-server", "-server-count", str(slots), "-skip-api-detection", "-disable-retries"]
    if trial:
        command += ["--cpp-events", str(trace)]
    command += [*extra, *cases]
    if stock_scheduler and trial:
        from stock_port_command import stock_command
        command,env=stock_command(command,env)
    with (out / "run.log").open("wb") as stream:
        rc = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=60).returncode
    records = [json.loads(s) for s in trace.read_bytes().splitlines()] if trace.exists() else []
    return dict(command=command, cwd=str(cwd), exit=rc, records=records,
                log=(out / "run.log").read_text(encoding="utf-8", errors="replace"))


def replay(exe, out, repetitions, stock_scheduler=False):
    rows = []
    for rep in range(repetitions):
        names = UNITS[rep % len(UNITS):] + UNITS[:rep % len(UNITS)]
        for mode in ("sequential-shared", "protected-shared", "parallel-isolated"):
            base = out / str(rep) / mode
            if mode == "parallel-isolated":
                with ThreadPoolExecutor(len(names)) as pool:
                    futures = [pool.submit(run, exe, base / str(i), base / f"log{i}", 1, [name], stock_scheduler=stock_scheduler)
                               for i, name in enumerate(names)]
                    results = [f.result() for f in futures]
            else:
                results = [run(exe, base / "shared", base / "log", 1 if mode == "sequential-shared" else 3, names, stock_scheduler=stock_scheduler)]
            intervals = {}
            exits = []
            for result in results:
                exits.append(result["exit"])
                for event in result["records"]:
                    group = event.get("group")
                    if group not in names:
                        continue
                    if event["event"] == "admitted":
                        assert ".slang-replays-test" in event["reservations"], event
                        intervals[group] = [event["run"] + event["us"] * 1000]
                    elif event["event"] == "group_done":
                        intervals[group].append(event["run"] + event["us"] * 1000)
                assert not any(e["event"] == "worker_fault" for e in result["records"])
            spans = sorted(intervals.values())
            assert set(intervals) == set(names) and not any(exits), (base, exits, intervals)
            overlap = any(a[1] > b[0] for a, b in zip(spans, spans[1:]))
            if mode != "parallel-isolated":
                assert not overlap, intervals
            rows.append(dict(rep=rep, mode=mode, exit_codes=exits, admission_windows_epoch_ns=intervals,
                             overlapped=overlap))
    return rows


def other_controls(exe, stock, out, stock_scheduler=False):
    fixture = out / "rollback"
    (fixture / "tests").mkdir(parents=True)
    wrong = fixture / "tests/wrong.slang"
    wrong.write_text(WRONG)
    rows = []
    for runner in (exe, stock):
        for case, want in ((UTF8, 0), ("tests/wrong.slang", 1)):
            test = run(runner, fixture, fixture / (("scheduled" if runner == exe else "stock") + "-" + str(want)), 1, [case], runner == exe, stock_scheduler=stock_scheduler)
            marker = ("FAILED test:" if want else "passed test:") + " '" + case + "'"
            assert test["exit"] == want and marker in test["log"], test["log"]
            rows.append(dict(case=case, command=test["command"], exit=test["exit"], marker=marker,
                             input_sha256=hashlib.sha256(wrong.read_bytes()).hexdigest()))
    for stale in (False, True):
        base = out / ("stale" if stale else "missing")
        (base / "tests").mkdir(parents=True)
        (base / "tests/stamp.slang").write_text("//TEST:COMPILE: -o tests/thing.tmp\n")
        artifact = base / "tests/thing.tmp"
        if stale:
            artifact.write_bytes(b"stale bytes\n")
        test = run(exe, base, base / "log", 1, ["tests/stamp.slang"],
                   extra=["--cpp-worker", sys.executable, "--cpp-worker-script",
                          str(Path(__file__).with_name("fault_worker.py").resolve())],
                   env=dict(os.environ, SLANG_FAULT_MODE="success", SLANG_FAULT_DIR=str(base)), stock_scheduler=stock_scheduler)
        errors = [e for e in test["records"] if e["event"] == "output_error"]
        assert test["exit"] != 0 and errors, test["log"]
        assert (artifact.read_bytes() if artifact.exists() else None) == (b"stale bytes\n" if stale else None)
        rows.append(dict(injection=base.name, exit=test["exit"], errors=errors))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "stock", "harness", "out"):
        p.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    p.add_argument("--repetitions", type=int, default=12)
    args = p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    args.out.mkdir(parents=True, exist_ok=False)
    with local_experiment():
        rows = other_controls(args.candidate, args.stock, args.out)
        (args.out / "rollback-and-freshness.json").write_text(json.dumps(rows, indent=2))
        rows = replay(args.candidate, args.out, args.repetitions)
        (args.out / "replay-directory.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
