"""Exercise worker supervision through the installed executable, including forced parent death."""
import argparse
from collections import Counter
import ctypes
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

CASES = ["slang-unit-test-tool/" + name + ".internal" for name in (
    "utf8Decode", "CDataLayoutReflectionStride", "CDataLayoutReflectionStrideWithScalarLayout",
    "CapabilityGeneratorFailsOnError", "CommandLineProcessReadAfterImmediateCrash")]
MODES = ("loss", "repeat-loss", "death", "orphan", "write", "hang", "noise", "truncated",
         "oversize", "wrong-id", "malformed", "expected", "skip", "cancel", "after-ack",
         "spawn", "stderr", "isolated", "late-noise", "bad-shutdown", "shutdown-hang", "bulk-late-noise", "slow-shutdown")
RESULT_PAIR_MODES = ("contradictory-pass", "contradictory-skip", "contradictory-once")
DIRECT_STDERR_MODES = ("stderr-sequence", "stderr-failed", "stderr-burst-late")

def alive(pid):
    if os.name == "nt":
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        handle = k.OpenProcess(0x100000, False, pid)
        if not handle:
            if ctypes.get_last_error() == 87:
                return False
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 258
        finally:
            k.CloseHandle(ctypes.c_void_p(handle))
    stat = Path(f"/proc/{pid}/stat")
    return stat.exists() and stat.read_text().split(") ", 1)[1][0] != "Z"

def log_events(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]

def run(exe, out, mode, seed, stock_scheduler=False):
    dest = out / f"{seed}-{mode}"
    dest.mkdir()
    events = dest / "events.jsonl"
    fixture = dest / "tests"
    fixture.mkdir()
    chosen = CASES.copy()
    random.Random(seed).shuffle(chosen)
    single = mode not in ("loss", "orphan", "cancel", "after-ack", "isolated", "stderr-sequence")
    chosen = chosen[:1] if single else chosen
    cli = [str(exe), "-use-fully-isolated-test-server" if mode == "isolated" else "-use-test-server",
           "-server-count", "1", "-skip-api-detection", "--cpp-events", str(events),
           "--cpp-worker", str(dest / "absent") if mode == "spawn" else sys.executable,
           "--cpp-worker-script", str(Path(__file__).with_name("fault_worker.py").resolve())]
    if mode != "cancel":
        cli.append("-disable-retries")
    if mode == "expected":
        expected = dest / "expected.txt"
        expected.write_text(chosen[0] + "\n")
        cli += ["-expected-failure-list", str(expected)]
    if mode == "write":
        path = fixture / "write.slang"
        path.write_text("//TEST:COMPILE: -Dlarge=" + "a" * 524288 + "\n")
        chosen = ["tests/write.slang"]
    cli += chosen
    cancel = dest / "cancel"
    cli += ["--cpp-cancel-file", str(cancel)]
    timeout_ms = 1500 if mode in ("hang", "write", "shutdown-hang") else 10000
    env = dict(os.environ, SLANG_FAULT_DIR=str(dest), SLANG_FAULT_MODE=mode,
               SLANG_TEST_RPC_TIMEOUT_MS=str(timeout_ms), PYTHONDONTWRITEBYTECODE="1")
    if stock_scheduler:
        from stock_port_command import stock_command
        cli,env=stock_command(cli,env)
    if mode == "after-ack":
        env["SLANG_CPP_DROP_AFTER_ACK"] = chosen[0]
    with (dest / "runner.log").open("wb") as file, subprocess.Popen(cli, cwd=dest, env=env,
               stdout=file, stderr=subprocess.STDOUT) as proc:
        try:
            if mode in ("death", "cancel"):
                limit = time.monotonic() + 15
                while time.monotonic() < limit and proc.poll() is None:
                    if (dest / "at-request").exists() and (mode == "death" or
                            (dest / "at-request").read_text() == "2"):
                        if mode == "death":
                            proc.kill()
                        else:
                            cancel.touch()
                        break
                    time.sleep(.025)
            rc = proc.wait(timeout=25)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
    pids = []
    for name in ("workers", "children"):
        path = dest / (name + ".txt")
        if path.exists():
            pids += [int(v) for v in path.read_text().split()]
    limit = time.monotonic() + 5
    while any(alive(pid) for pid in pids) and time.monotonic() < limit:
        time.sleep(.05)
    records = log_events(events)
    faults = [r for r in records if r["event"] == "worker_fault"]
    finals = [r for r in records if r["event"] in ("disposition", "cancelled")]
    ids = Counter(r["case"] for r in finals)
    recovered = mode in ("loss", "orphan", "after-ack", "expected", "skip", "stderr", "isolated", "slow-shutdown",
                         "contradictory-once", "stderr-sequence", "stderr-burst-late")
    errors = []
    if (rc == 0) != recovered:
        errors.append("unexpected process exit")
    if any(alive(pid) for pid in pids):
        errors.append("surviving process")
    if mode == "death":
        if not (dest / "at-request").exists() or not (dest / "children.txt").exists():
            errors.append("forced-death injection did not reach a live worker and descendant")
        # The external monitor owns the crash ledger when the coordinator cannot write again.
        missing = [c for c in chosen if c not in ids]
        (dest / "external-cancellation.json").write_text(json.dumps(missing))
        ids.update(missing)
    shutdown_faults = [r for r in records if r["event"] == "shutdown_fault"]
    expected_shutdown = {"late-noise":"unsolicited stdout during shutdown",
                         "bad-shutdown":"abnormal exit during shutdown","shutdown-hang":"shutdown deadline expired"}
    expected_shutdown["bulk-late-noise"] = "unsolicited stdout during shutdown"
    if mode == "slow-shutdown":
        stops = [r for r in records if r["event"] == "worker_stop"]
        if len(stops) != 1 or stops[0].get("shutdown_elapsed_us",0) < 2800000 or shutdown_faults:
            errors.append("healthy delayed worker did not retire normally")
    if mode == "bulk-late-noise" and (len(shutdown_faults) != 1 or
            shutdown_faults[0].get("stdout_bytes") != 262144 or
            len(shutdown_faults[0].get("stdout_excerpt","")) != 256):
        errors.append("incomplete shutdown drain or unbounded excerpt")
    if mode in expected_shutdown:
        if len(shutdown_faults) != 1 or shutdown_faults[0]["fault"] != expected_shutdown[mode]:
            errors.append("missing or incorrect shutdown fault")
        if any(r.get("result") != 1 for r in finals):
            errors.append("acknowledged passing result changed")
    if ids != Counter(chosen):
        errors.append("lost or duplicate final")
    fault_counts = Counter(r["case"] for r in faults)
    if max(fault_counts.values(), default=0) > 2:
        errors.append("excess transport attempts")
    if mode in ("repeat-loss", "noise", "truncated", "oversize", "wrong-id", "malformed", "spawn") and len(faults) != 2:
        errors.append("missing failed replay")
    if mode in ("loss", "orphan") and len(faults) != 1:
        errors.append("in-flight request did not replay exactly once")
    if mode in ("hang", "write") and (len(faults) != 1 or faults[0]["stage"] != ("write" if mode == "write" else "read")):
        errors.append("wrong deadline stage")
    if mode == "isolated" and len(set(pids)) != len(chosen):
        errors.append("missing per-request isolation")
    if mode == "after-ack" and (not any(r["event"] == "injected_loss_after_ack" for r in records) or
                               sum(r["event"] == "dispatch" for r in records) != len(chosen)):
        errors.append("acknowledged request replayed or injection missing")
    if mode in ("skip", "expected") and [r.get("result") for r in finals] != [0 if mode == "skip" else 2]:
        errors.append("wrong intentional verdict")
    if mode == "cancel" and not any(r["event"] == "pending_retry" for r in records):
        errors.append("cancellation missed pending retry")
    if mode in RESULT_PAIR_MODES:
        dispatches = [r for r in records if r["event"] == "dispatch"]
        acks = [r["request"] for r in records if r["event"] == "ack"]
        persistent = mode != "contradictory-once"
        if (len(dispatches) != 2 or [r["replay"] for r in dispatches] != [0, 1] or
                len({r["generation"] for r in dispatches}) != 2 or
                len({r["request"] for r in dispatches}) != 2):
            errors.append("contradictory reply did not trigger a fresh-generation replay")
        expected_acks = [dispatches[1]["request"]] if not persistent and len(dispatches) == 2 else []
        if (len(faults) != 1 + int(persistent) or any(r["stage"] != "decode" for r in faults)
                or acks != expected_acks
                or [r["result"] for r in finals] != [3 if persistent else 1]):
            errors.append("wrong fault, acknowledgement or final verdict for contradictory reply")
    if mode in DIRECT_STDERR_MODES:
        log = (dest / "runner.log").read_text(encoding="utf-8", errors="replace")
        prefix = "test-server stderr "
        chunks = [json.loads(line[len(prefix):]) for line in log.splitlines() if line.startswith(prefix)]
        text = "".join(chunk["text"] for chunk in chunks)
        requests = [r["request"] for r in records if r["event"] == "ack"]
        expected = "".join(f"direct native request {rid}\n" for rid in requests)
        if mode == "stderr-sequence":
            expected += "native quit diagnostic\n"
        elif mode == "stderr-burst-late":
            expected = "!" * 262144 + "native quit diagnostic\n"
        omitted = sum(chunk["omitted_bytes"] for chunk in chunks)
        if (faults or shutdown_faults or len(requests) != len(chosen)
                or any(r["result"] != (3 if mode == "stderr-failed" else 1) for r in finals)
                or not chunks or any(chunk["pid"] not in pids for chunk in chunks)
                or any(len(chunk["text"].encode()) > 4096 for chunk in chunks)
                or (omitted != 0 and mode != "stderr-burst-late")
                or expected[omitted:] != text or len(text) + omitted != len(expected)):
            errors.append("lost, duplicated or misattributed native stderr, or changed case outcome")
    return dict(seed=seed, mode=mode, exit=rc, observed_pids=pids,
                survivors=[pid for pid in pids if alive(pid)], final_ids=dict(ids),
                shutdown_faults=shutdown_faults, faults=[{k: r.get(k) for k in ("fault", "stage", "pid", "request", "ordinal", "generation",
                         "last_acknowledged_case", "exit", "replay")} for r in faults], errors=errors)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=lambda p: Path(p).resolve())
    parser.add_argument("out", type=lambda p: Path(p).resolve())
    parser.add_argument("--stock-scheduler", action="store_true", help="Exercise the existing slang-test entry point")
    parser.add_argument("--seeds", nargs="+", type=int, default=[17,17,31])
    parser.add_argument("--modes", nargs="+", choices=MODES + RESULT_PAIR_MODES + DIRECT_STDERR_MODES, default=MODES)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []
    for rep, seed in enumerate(args.seeds):
        target = args.out / str(rep)
        target.mkdir()
        modes = list(args.modes)
        random.Random(seed).shuffle(modes)
        for mode in modes:
            rows.append(run(args.executable, target, mode, seed, args.stock_scheduler))
            (args.out / "summary.json").write_text(json.dumps(rows, indent=2))
    print(f"{len(rows)} controls, {sum(bool(r['errors']) for r in rows)} with discrepancies")
    return int(any(r["errors"] for r in rows))

if __name__ == "__main__":
    sys.exit(main())
