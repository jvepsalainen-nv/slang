"""Replay the Release four-core callback assertion directly against frozen native workers."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Barrier

from archive_evidence import bundle, digest
from replay_trial_review import read, save
from trial_sampler import measure

sys.path.append(str(Path(__file__).resolve().parent / "server-profile"))
from pipe_control import packet, read as read_frame

MODULE = "gfx-unit-test-tool"
TEST = "coreDebugBridgeHandlesConcurrentMessages"
ASSERTIONS = ("callback.getString().getLength() > 0", "capturedLength > 0")
REQUESTS = 128


def drive(exe, directory, lanes, blocking_stdin):
    rendezvous = Barrier(lanes, timeout=30)
    command = [exe, "-parent-pid", str(os.getpid())]
    if blocking_stdin:
        command.append("-blocking-stdin")

    def worker(lane):
        private = directory / str(lane)
        private.mkdir()
        with (private / "stderr.log").open("wb") as error, subprocess.Popen(
            command, cwd=private,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=error,
        ) as proc:
            try:
                with (private / "replies.jsonl").open("w", encoding="utf-8") as log:
                    for sequence in range(REQUESTS // lanes):
                        # Start each wave together, including the first load of the unit module.
                        rendezvous.wait()
                        call = dict(jsonrpc="2.0", method="unitTest", id=sequence,
                                    params=dict(moduleName=MODULE, testName=TEST, enabledApis=0,
                                                enableDebugLayers=False))
                        proc.stdin.write(packet(call))
                        proc.stdin.flush()
                        reply = read_frame(proc.stdout)
                        if reply.get("id") != sequence or "result" not in reply:
                            raise ValueError(f"Unexpected native response in lane {lane}: {reply}")
                        print(json.dumps(reply), file=log, flush=True)
                proc.stdin.close()
                if proc.wait(timeout=10) != 0:
                    raise ValueError(f"Native worker exited with {proc.returncode}")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    with ThreadPoolExecutor(max_workers=lanes) as pool:
        list(pool.map(worker, range(lanes)))


def trial(root, harness):
    sys.path.insert(0, str(harness))
    from host_lock import local_experiment

    output = root / "debug-callback-control"
    with local_experiment():
        output.mkdir(exist_ok=True)
        rows = []
        for side, lanes in (("stock", 1), ("scheduled", 4), ("stock", 4), ("scheduled", 1)):
            protocol = read(root / "arms" / ("release-default-4c-4s-" + side) / "protocol.json")
            directory = output / f"{side}-{lanes}"
            sdk = Path(protocol["command"][0]).parent
            exe = sdk / "test-server.exe"
            binaries = {name:digest(sdk / name) for name in (exe.name, MODULE+".dll", "gfx.dll")}
            if binaries[exe.name] != protocol["runtime_binaries"][exe.name]:
                raise ValueError(f"Native worker differs from the original suite in {sdk}")
            if rows and binaries[MODULE+".dll"] != rows[0]["binaries"][MODULE+".dll"]:
                raise ValueError("The graphics-unit module differs between variants")
            if not (directory / "run.json").exists():
                directory.mkdir(exist_ok=False)
                cmd = [sys.executable, "-B", str(Path(__file__).resolve()), "drive",
                       str(exe), str(directory), str(lanes)]
                if side == "scheduled":
                    cmd.append("--blocking-stdin")
                env = {k:v for k,v in os.environ.items()
                       if not k.startswith(("SLANG_CPP_", "SLANG_TOT_", "SLANG_FAULT_"))}
                env["PATH"] = str(sdk) + os.pathsep + env["PATH"]
                measure(directory, directory / "run", cmd, affinity=int(protocol["mask"],16),
                        samples_enabled=False, deadline_s=240, env=env)
            job = read(directory / "run.json")
            if (job["exit_code"] or job.get("supervisor_intervention") or job["surviving_descendants"]
                or job["remaining_after_cleanup"]
                or job["verified_tree_empty_s"] is None or job["job_affinity_mask"] != protocol["mask"]):
                raise ValueError(f"Incomplete or uncontained direct-worker trial in {directory}")
            counts = Counter()
            for lane in range(lanes):
                with (directory / str(lane) / "replies.jsonl").open(encoding="utf-8") as log:
                    replies = [json.loads(line) for line in log]
                if [r["id"] for r in replies] != list(range(REQUESTS // lanes)):
                    raise ValueError(f"Missing or reordered replies in lane {lane}")
                for reply in replies:
                    result = reply["result"]
                    if result["returnCode"] == 0:
                        counts["pass"] += 1
                    elif all(s in result.get("stdError", "") for s in ASSERTIONS):
                        counts["both_original_assertions"] += 1
                    else:
                        counts["other_failure"] += 1
            rows.append(dict(side=side, lanes=lanes, requests=REQUESTS, logical=protocol["logical"],
                             binaries=binaries, responses=dict(counts), remaining=job["remaining_after_cleanup"]))
        review = Path(__file__).resolve().parents[1] / "slang-test-cpp/review/stock-ports-default-core-sweep"
        files = [p for p in output.rglob("*") if p.is_file() and p.name != "run.activity-live.jsonl"]
        archive = bundle(review/"debug-callback-control.zip", files, output)
        save(review/"debug-callback-control.json", dict(test=TEST, runs=rows, archive=archive))
        print(json.dumps(rows, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    control = subs.add_parser("trial")
    control.add_argument("root", type=Path)
    control.add_argument("harness", type=Path)
    child = subs.add_parser("drive")
    child.add_argument("exe", type=Path)
    child.add_argument("directory", type=Path)
    child.add_argument("lanes", type=int, choices=(1,4))
    child.add_argument("--blocking-stdin", action="store_true")
    args = parser.parse_args()
    if args.action == "trial":
        trial(args.root.resolve(), args.harness.resolve())
    else:
        drive(args.exe.resolve(), args.directory.resolve(), args.lanes, args.blocking_stdin)
