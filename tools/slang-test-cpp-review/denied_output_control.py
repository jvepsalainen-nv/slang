"""Replay gh-7522 with a writable result, a locked empty result, and locked stale passing bytes."""
import argparse
from contextlib import contextmanager, nullcontext
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import shutil
import sys

from ledger import ledger
from archive_evidence import digest


@contextmanager
def deny_replacement(path):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    # FILE_SHARE_READ lets FileCheck inspect the bytes while denying writers and deletions.
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        if not kernel.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "stock_arm", "candidate_arm", "out", "harness"):
        parser.add_argument(arg, type=lambda s: Path(s).resolve())
    parser.add_argument("--candidate", type=lambda s: Path(s).resolve(),
                        help="Use a supplemental build with the original candidate arm's allocation and fixture")
    args = parser.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from trial_sampler import measure

    relative = Path("tests/bugs/gh-7522.slang")
    key = relative.as_posix() + " (llvm)"
    cases = {relative.as_posix() + f" ({backend})" for backend in ("cpu", "cuda", "llvm")}
    read = lambda path: json.loads(path.read_bytes())
    source_sha = digest(args.source/relative)
    args.out.mkdir(parents=True, exist_ok=False)
    result, errors = [], []
    with local_experiment():
        for label, arm in (("stock", args.stock_arm), ("prototype", args.candidate_arm)):
            protocol = read(arm/"protocol.json")
            executable = Path(protocol["command"][0])
            if digest(executable) != protocol["executable_sha256"]:
                raise ValueError(f"{label} executable differs from the original full-suite arm")
            if label == "prototype" and args.candidate:
                executable = args.candidate
            runner_sha = digest(executable)
            staged_source = Path(protocol["fixture"])/relative
            if staged_source.read_text(encoding="utf-8") != (args.source/relative).read_text(encoding="utf-8"):
                raise ValueError(f"{label} test source differs from the original full-suite fixture")
            for mode in ("writable", "locked-empty", "locked-passing"):
                directory = args.out / (label + "-" + mode)
                fixture = directory/"fixture"
                test = fixture/relative
                test.parent.mkdir(parents=True)
                shutil.copyfile(args.source/relative, test)
                target = test.with_name(test.name + ".llvm.actual.txt")
                initial = b"1\n1\n" if mode == "locked-passing" else b""
                if mode != "writable":
                    target.write_bytes(initial)
                command = [str(executable), "-use-test-server", "-server-count", str(protocol["worker_ceiling"]),
                           "-disable-retries", relative.as_posix()]
                if label == "prototype":
                    command.extend(["--cpp-events",str(directory/"events.jsonl")])
                with deny_replacement(target) if mode != "writable" else nullcontext():
                    measure(fixture, directory/"run", command, affinity=int(protocol["mask"],16),
                            samples_enabled=False, deadline_s=120)
                rows = ledger(directory)
                run = read(directory/"run.json")
                data = target.read_bytes() if target.exists() else None
                log = (directory/"run.log").read_text(encoding="utf-8", errors="replace")
                diagnostics = [line for line in log.splitlines() if
                               "failed to open output file" in line and "gh-7522.slang.llvm.actual.txt" in line]
                wanted = "pass" if mode == "writable" else "fail"
                signals = {case:r["final"] for case,r in rows.items()}
                if (set(rows) != cases or signals.get(key) != wanted or any(r["final_reports"] != 1 for r in rows.values())
                        or any(signals.get(case) != "pass" for case in cases - {key})
                        or run["exit_code"] != int(wanted == "fail") or run["remaining_after_cleanup"]
                        or bool(diagnostics) != (mode != "writable")
                        or run.get("supervisor_intervention") or data != (b"1\n1\n" if mode=="writable" else initial)):
                    errors.append(directory.name)
                result.append(dict(runner=label, mode=mode, cases=signals, exit=run["exit_code"],
                                   remaining_after_cleanup=run["remaining_after_cleanup"], command=command,
                                   runner_sha256=runner_sha,
                                   source_sha256=source_sha,
                                   final_bytes_hex=data.hex() if data is not None else None,
                                   output_open_diagnostic=diagnostics))
            (args.out/"summary.json").write_text(json.dumps(dict(runs=result, errors=errors),indent=2))
    if errors:
        raise ValueError(f"Native output control discrepancies: {errors}")


if __name__ == "__main__":
    main()
