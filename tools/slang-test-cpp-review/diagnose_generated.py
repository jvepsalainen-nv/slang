"""Compare complete generated runs at 16 slots and timestamp the console's first result per phase."""
import argparse
import json
from pathlib import Path
import re
import sys
import threading
import time

from measure import run_arm

RESULT = re.compile(rb"(?:passed test:|FAILED test:|failed\(expected\) test:|ignored test:|failed\(pending retry\)) '([^']+)'")


def watch_console(path, done, markers):
    while not path.exists():
        if done.wait(.1):
            return
    with path.open("rb") as stream:
        tail = b""
        while True:
            data = stream.read()
            if data:
                now = time.time_ns()
                lines = (tail + data).split(b"\n")
                tail = lines.pop()
                for line in lines:
                    for case in RESULT.findall(line):
                        phase = case.partition(b"/")[0].decode("utf-8", errors="replace")
                        markers.setdefault(phase, {"observed_utc_ns": now, "case": case.decode("utf-8", errors="replace")})
            elif done.is_set():
                return
            done.wait(.1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "harness", "bin", "candidate", "history", "out"):
        parser.add_argument("--" + name, required=True, type=lambda s: Path(s).resolve())
    parser.add_argument("--physical-cores", type=int, choices=(8,16), default=8)
    parser.add_argument("--modes", nargs="+", choices=("history","stock","compatible","history-no-events"),
                        default=("history","stock","compatible","history-no-events"))
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment
    for mode in args.modes:
        dest = args.out / mode
        with local_experiment():
            done = threading.Event()
            markers = {}
            watcher = threading.Thread(target=watch_console, args=(dest/"run.log", done, markers))
            watcher.start()
            try:
                opts = ["--source", str(args.source), "--harness", str(args.harness), "--bin", str(args.bin),
                        "--out", str(dest), "--suite", "generated", "--workers", "16",
                        "--physical-cores", str(args.physical_cores)]
                if mode != "stock":
                    opts += ["--runner", str(args.candidate), "--order", mode.split("-")[0]]
                    if mode.startswith("history"):
                        opts += ["--history", str(args.history)]
                    if mode.endswith("no-events"):
                        opts += ["--no-events"]
                run_arm(opts)
            finally:
                done.set()
                watcher.join()
            run = json.loads((dest/"run.json").read_bytes())
            for value in markers.values():
                value["observed_from_launch_s"] = (value["observed_utc_ns"] - run["launch_utc_ns"]) / 1e9
            (dest/"console-phases.json").write_text(json.dumps(markers, indent=2) + "\n")


if __name__ == "__main__":
    main()
