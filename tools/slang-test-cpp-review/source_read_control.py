"""Exercise native read failure and a source edit during ordered discovery on Windows."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import sys
import time
from contextlib import ExitStack
from ledger import VERDICT


def check(exe, out, stock_scheduler=False):
    tests = out / "tests"
    tests.mkdir(parents=True, exist_ok=False)
    names = ["tests/" + s + ".slang" for s in ("00", "01", "02", "03")]
    directive = "//TEST:COMPILE:\n"
    for name in names:
        (out / name).write_text(directive)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    open_file.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    events = out / "events.jsonl"
    command = [str(exe), "-use-test-server", "-server-count", "4", "-skip-api-detection",
               "-disable-retries", "-v", "verbose", "-dry-run", "--cpp-events", str(events), *names]
    env=None
    if stock_scheduler:
        from stock_port_command import stock_command
        command,env=stock_command(command)
    with ExitStack() as stack:
        for name in names[:2]:
            handle = open_file(str(out / name), 0x80000000, 0, None, 3, 0, None)
            if handle == wintypes.HANDLE(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            stack.callback(kernel.CloseHandle, handle)
        with subprocess.Popen(command, cwd=out, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            try:
                # The second locked source holds the parser in native retry after the first
                # is queued. Other readers can already have captured the third source.
                until = time.monotonic() + 15
                while time.monotonic() < until and proc.poll() is None:
                    if events.exists() and b'"event":"queued"' in events.read_bytes():
                        break
                    time.sleep(.005)
                else:
                    raise RuntimeError("The first locked file was never queued")
                (out / names[2]).write_text(directive * 2)
                log = proc.communicate(timeout=20)[0]
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    (out / "run.log").write_bytes(log)
    text = log.decode(errors="replace").splitlines()
    failures = [m[2] for line in text for m in VERDICT.finditer(line) if m[1] == "FAILED test:"]
    assert sorted(failures) == names[:2], failures
    for name in names[:2]:
        assert sum("Failed to read test file '" + name + "'" in line for line in text) == 1, text
        for attempt in (2, 3):
            assert any(f"Retrying to read test file '{name}' (attempt {attempt})" in line for line in text)
    selected = [s for s in text[:text.index("===")] if s.startswith("tests/")]
    assert selected == [names[2]+".0", names[2]+".1", names[3]], selected
    assert proc.returncode == 1, proc.returncode
    (out / "summary.json").write_text(json.dumps(dict(command=command, locked_failures=failures,
                                        updated_and_sibling_directives=selected, exit=proc.returncode), indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("exe", "out", "harness"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    args = p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        check(args.exe, args.out)
