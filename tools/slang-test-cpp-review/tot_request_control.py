"""Exercise pre-write cancellation and migrated native-worker death under the workstation lock."""

import argparse
from collections import Counter
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from faults import alive

# These are vetted, self-contained files with in-source checks in the frozen training set.
FILES = (
    "tests/front-end/modern-syntax-semantic.slang",
    "tests/bugs/infer-var-type-constant-folding.slang",
    "tests/bugs/optional-generic.slang",
    "tests/preprocessor/line-macro.slang",
)


def ledger(arm):
    p = arm / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(row) for row in p.read_bytes().split(b"\n")[:-1] if row]


def await_event(arm, proc, predicate):
    end = time.monotonic() + 90
    while time.monotonic() < end and proc.poll() is None:
        found = predicate(ledger(arm))
        if found:
            return found
        time.sleep(0.02)
    raise RuntimeError(
        f"Native control boundary not reached in {arm}; exit {proc.poll()}"
    )


class NativeWorker:
    """Keep the Windows process object open while checking and injecting the native fault."""

    def __init__(self, pid, path):
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        self.k = k
        self.handle = k.OpenProcess(0x100000 | 0x1000 | 0x0800 | 0x0001, False, pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            name, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
            if not k.QueryFullProcessImageNameW(
                self.handle, 0, name, ctypes.byref(size)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            if Path(name.value).resolve() != path.resolve():
                raise ValueError(f"Unexpected real worker image {name.value}")
        except BaseException:
            self.close()
            raise

    def suspend(self):
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtSuspendProcess.argtypes = [wintypes.HANDLE]
        ntdll.NtSuspendProcess.restype = ctypes.c_long
        status = ntdll.NtSuspendProcess(self.handle)
        if status != 0:
            raise RuntimeError(f"NtSuspendProcess failed with {status:#x}")

    def terminate(self):
        if not self.k.TerminateProcess(self.handle, 37) or self.k.WaitForSingleObject(
            self.handle, 5000
        ):
            raise RuntimeError("The suspended test-server did not exit")

    def close(self):
        self.k.CloseHandle(self.handle)


def select(rows, kind):
    return [e for e in rows if e["event"] == kind]


def evidence(arm, proc_exit, mode):
    rows = ledger(arm)
    (held,) = select(rows, "request_control_granted")
    ticket = held["ticket"]
    assert held["physical"] != held["home"]
    initial = {e["case"] for e in select(rows, "manifest") if not e["retry"]}
    finals = Counter(
        e["case"] for e in rows if e["event"] in ("disposition", "cancelled")
    )
    assert initial and finals == Counter(initial)
    assert {e["group"] for e in select(rows, "admitted")} == {
        e["group"] for e in select(rows, "group_done")
    }
    (accounted,) = select(rows, "accounted")
    assert len(initial) == accounted["final"] == accounted["selected"]
    pids = sorted({e["pid"] for e in rows if e.get("pid", 0) > 0})
    assert pids and not any(alive(pid) for pid in pids)
    if mode == "cancel-held":
        cancelled = select(rows, "request_cancelled")
        assert proc_exit != 0 and accounted["failed"]
        assert any(e["stage"] == "queued" and e["physical"] == -1 for e in cancelled)
        assert any(
            e["stage"] == "before_dispatch" and e["ticket"] == ticket for e in cancelled
        )
        assert any(
            e["group"] == FILES[0] for e in select(rows, "request_group_cancelled")
        )
        cancelled_tickets = {e["ticket"] for e in cancelled}
        assert not any(
            e["request_ticket"] in cancelled_tickets for e in select(rows, "dispatch")
        )
        assert not select(rows, "request_control_written")
        detail = dict(
            cancelled_waits=cancelled,
            private_group=select(rows, "request_group_cancelled"),
        )
    else:
        assert proc_exit == 0 and not accounted["failed"]
        sent = [e for e in select(rows, "dispatch") if e["request_ticket"] == ticket]
        (failure,) = select(rows, "worker_fault")
        (ack,) = [e for e in select(rows, "ack") if e["request_ticket"] == ticket]
        assert [e["replay"] for e in sent] == [0, 1] and [
            e["attempt"] for e in sent
        ] == [1, 1]
        assert (
            failure["request_ticket"] == ticket
            and failure["pid"] == held["pid"]
            and failure["stage"] == "read"
        )
        assert ack["pid"] != held["pid"] and ack["generation"] != failure["generation"]
        assert ack["physical_slot"] == failure["physical_slot"] == held["physical"]
        assert ack["case"] == held["case"] and not select(rows, "shutdown_fault")
        detail = dict(transport_failure=failure, replay_ack=ack)
    result = dict(
        exit=proc_exit,
        mode=mode,
        granted=held,
        selected=len(initial),
        final=len(finals),
        workers=pids,
        all_workers_exited=True,
        **detail,
    )
    (arm / "control-result.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    return result


def run_locked(root, prior):
    exe = root / "prototype/Release/bin/slang-test-cpp.exe"
    for mode in ("cancel-held", "kill-before-send"):
        dest = root / "controls" / mode
        if (dest / "control-result.json").is_file():
            continue
        dest.mkdir(parents=True, exist_ok=False)
        fixture = dest / "fixture"
        for f in FILES:
            target = fixture / f
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(prior / "upstream" / f, target)
        manifest = dest / "control-manifest.tsv"
        lines = (root / "request-manifest.tsv").read_text(encoding="ascii").splitlines()
        allowed = {
            f.encode().hex() for f in FILES[(1 if mode == "cancel-held" else 0) :]
        }
        selected = [s for s in lines if s.split("\t")[0] in allowed]
        assert {s.split("\t")[0] for s in selected} == allowed
        manifest.write_text("\n".join(selected) + "\n", encoding="ascii")
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(
                ("SLANG_CPP_", "SLANG_TOT_", "SLANG_GPU_", "SLANG_FAULT_")
            )
        }
        overrides = dict(
            SLANG_CPP_EVENTS=str(dest / "events.jsonl"),
            SLANG_TOT_DEVICE_RUN_DIR=str(dest),
            SLANG_TOT_DEVICE_TRAIN="1",
            SLANG_TOT_REQUEST_POLICY="key",
            SLANG_TOT_REQUEST_TEST_GATE=mode,
            SLANG_TOT_REQUEST_TEST_PRIVATE_FILE=FILES[0],
            SLANG_TOT_REQUEST_OWNERS="4" if mode == "cancel-held" else "1",
            SLANG_TOT_REQUEST_MANIFEST=str(manifest),
            SLANG_CPP_CANCEL_FILE=str(dest / "cancel"),
            SLANG_TEST_RPC_TIMEOUT_MS="60000",
        )
        env.update(overrides)
        env["PATH"] = str(exe.parent) + os.pathsep + env["PATH"]
        cmd = [
            str(exe),
            "-use-test-server",
            "-server-count",
            "4",
            "-disable-retries",
            *FILES,
        ]
        (dest / "protocol.json").write_text(
            json.dumps(dict(command=cmd, env=overrides, fixture=str(fixture)), indent=2)
            + "\n"
        )
        with (
            (dest / "runner.log").open("wb") as stream,
            subprocess.Popen(
                cmd, cwd=fixture, env=env, stdout=stream, stderr=subprocess.STDOUT
            ) as proc,
        ):
            try:
                (held,) = await_event(
                    dest, proc, lambda rows: select(rows, "request_control_granted")
                )
                if mode == "cancel-held":
                    await_event(
                        dest,
                        proc,
                        lambda rows: (
                            any(
                                e["group"] == FILES[0]
                                for e in select(rows, "request_group_wait")
                            )
                            and len(select(rows, "request_ready"))
                            > len(select(rows, "request_pick"))
                        ),
                    )
                    (dest / "cancel").touch()
                else:
                    worker = NativeWorker(held["pid"], exe.with_name("test-server.exe"))
                    try:
                        worker.suspend()
                        (dest / "release-migrated-worker").touch()
                        await_event(
                            dest,
                            proc,
                            lambda rows: select(rows, "request_control_written"),
                        )
                        worker.terminate()
                    finally:
                        worker.close()
                result = proc.wait(timeout=120)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=10)
        evidence(dest, result, mode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "prior", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment

    with local_experiment():
        run_locked(args.root, args.prior)
