"""Synchronize two genuine replay unit calls from independent trial coordinators for a positive control."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def frame(call):
    body = json.dumps(call).encode()
    return f"Content-Length: {len(body)}\r\n\r\n".encode()+body


def read_frame(stream):
    header = stream.readline()
    if not header:
        return None
    if not header.lower().startswith(b"content-length:") or stream.readline() != b"\r\n":
        raise ValueError(f"unexpected native frame {header[:128]!r}")
    length = int(header.split(b":", 1)[1])
    if not 0 <= length <= 64 * 1024**2:
        raise ValueError("invalid native reply length")
    body = stream.read(length)
    if len(body) != length:
        raise EOFError("native worker truncated its response")
    return json.loads(body)


def proxy():
    gate = Path(os.environ["SLANG_REPLAY_GATE"])
    with subprocess.Popen([os.environ["SLANG_REPLAY_SERVER"], "-parent-pid", str(os.getpid())],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        call = read_frame(sys.stdin.buffer)
        if not call or call["method"] != "unitTest":
            return 2
        # A restarted worker must replay without waiting for a peer that already completed.
        marker = gate / (os.environ["SLANG_REPLAY_SIDE"] + ".ready")
        warm = dict(call, id=0, params=dict(call["params"], testName="utf8Decode"))
        worker.stdin.write(frame(warm))
        worker.stdin.flush()
        result = read_frame(worker.stdout)
        if not result or result["id"] != 0 or result["result"]["returnCode"]:
            return 3
        marker.touch()
        deadline = time.monotonic() + 10
        while len(list(gate.glob("*.ready"))) != 2:
            if time.monotonic() >= deadline:
                return 4
            time.sleep(.001)
        with (gate / (os.environ["SLANG_REPLAY_SIDE"]+".jsonl")).open("a") as log:
            print(json.dumps(dict(request=call["id"], dispatch_ns=time.time_ns(), native_pid=worker.pid)), file=log, flush=True)
            worker.stdin.write(frame(call))
            worker.stdin.flush()
            result = read_frame(worker.stdout)
            print(json.dumps(dict(request=call["id"], finished_ns=time.time_ns(), native_exit=worker.poll(),
                                  return_code=result["result"]["returnCode"] if result else None)), file=log, flush=True)
        if result is None:
            return 5
        sys.stdout.buffer.write(frame(result))
        sys.stdout.buffer.flush()
        worker.stdin.close()
        worker.wait(timeout=5)
        return 0


def main():
    import argparse
    from isolation_controls import UNITS, run
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "harness", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    records = []
    with local_experiment(), ThreadPoolExecutor(2) as pool:
        for i in range(12):
            for mode in (("parallel-shared","parallel-isolated") if i%2 == 0 else ("parallel-isolated","parallel-shared")):
                base = args.out / str(i) / mode
                gate = base / "gate"
                gate.mkdir(parents=True)
                def side(index):
                    case = UNITS[index]
                    env = dict(os.environ, SLANG_REPLAY_GATE=str(gate), SLANG_REPLAY_SIDE=str(index),
                               SLANG_REPLAY_SERVER=str(args.candidate.with_name("test-server.exe")),
                               SLANG_TEST_RPC_TIMEOUT_MS="15000")
                    result = run(args.candidate, base / (str(index) if mode == "parallel-isolated" else "shared"),
                                 base / ("log"+str(index)), 1, [case],
                                 extra=["--cpp-worker", sys.executable, "--cpp-worker-script", str(Path(__file__).resolve())],
                                 env=env)
                    observed = [json.loads(v) for v in (gate / f"{index}.jsonl").read_text().splitlines()]
                    faults = [e for e in result["records"] if e["event"] == "worker_fault"]
                    assert observed and observed[0].get("dispatch_ns"), observed
                    return dict(case=case, exit=result["exit"], native=observed, faults=faults)
                futures = [pool.submit(side,index) for index in (0,1)]
                sides = [f.result() for f in futures]
                if mode == "parallel-isolated":
                    assert all(s["exit"] == 0 and not s["faults"] for s in sides), sides
                records.append(dict(rep=i, mode=mode, sides=sides))
                (args.out / "observations.json").write_text(json.dumps(records,indent=2))


if __name__ == "__main__":
    if os.environ.get("SLANG_REPLAY_GATE"):
        raise SystemExit(proxy())
    main()
