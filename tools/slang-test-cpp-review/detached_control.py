"""Verify Linux worker-tree cleanup when a tool starts a separate session."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import signal
import time

from faults import run


def reap_adopted():
    # This single-threaded auditor only reaps and signals its own children.
    # The worker may disappear just before its guardian finishes reaping it.
    # Allow the guardian its documented three-second teardown window.
    natural_deadline = time.monotonic() + 3.5
    deadline = time.monotonic() + 5
    killed = set()
    while time.monotonic() < deadline:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return sorted(killed)
        if pid:
            continue
        if time.monotonic() < natural_deadline:
            time.sleep(.01)
            continue
        for value in Path("/proc/thread-self/children").read_text().split():
            adopted = int(value)
            os.kill(adopted, signal.SIGKILL)
            killed.add(adopted)
        time.sleep(.01)
    raise RuntimeError("external auditor could not reap its children")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=lambda p: Path(p).resolve())
    parser.add_argument("output", type=lambda p: Path(p).resolve())
    parser.add_argument("--seeds", type=int, nargs="+", default=[17, 18, 31])
    args = parser.parse_args()
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0):  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), "prctl")
    os.environ["SLANG_FAULT_DETACH"] = "1"
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    for seed in args.seeds:
        try:
            row = run(args.executable, args.output, "death", seed)
        finally:
            externally_killed = reap_adopted()
        row["external_cleanup_pids"] = externally_killed
        results.append(row)
        (args.output / "summary.json").write_text(json.dumps(results, indent=2))
    return int(any(row["errors"] or row["external_cleanup_pids"] for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
