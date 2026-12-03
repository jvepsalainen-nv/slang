"""Exercise automatic replay directory ownership using four real native test-server processes."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.append(str(Path(__file__).with_name("server-profile")))
from pipe_control import packet, read, unit

CASES = ("replayFileSystemProxyGetPathType", "replayContextFullRoundTrip",
         "replayContextDtorLeavesSingletonClean", "replayContextRecordStaticCallSkipsLockWhenIdle")


def run_case(server, directory, case):
    request = unit(1)
    request["params"]["testName"] = case
    env = os.environ.copy()
    env.pop("SLANG_RECORD_PATH", None)
    env.pop("SLANG_RECORD_LAYER", None)
    quit_request = dict(jsonrpc="2.0", method="quit", id=2, params={})
    result = subprocess.run([server, "-parent-pid", str(os.getpid())], cwd=directory, env=env,
                            input=packet(request) + packet(quit_request), capture_output=True, timeout=45)
    reply = read(io.BytesIO(result.stdout))
    if result.returncode or reply["id"] != 1 or reply["result"]["returnCode"] != 0:
        raise RuntimeError(f"{case} failed: {reply}, {result.stderr!r}")


def signature(folder):
    return tuple(hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in ("stream.bin", "index.bin"))


def check(server, out, window_ms=1000):
    expected = Counter()
    for case in CASES:
        ref = out / "reference" / case
        ref.mkdir(parents=True)
        run_case(server, ref, case)
        sessions = list((ref / ".slang-replays").iterdir())
        if not sessions:
            raise RuntimeError(f"No native recording for {case}")
        expected.update(map(signature, sessions))
    shared = out / "shared"
    root = shared / ".slang-replays"
    root.mkdir(parents=True)
    # Force pre-existing timestamp collisions without changing the recorder or host clock.
    first_ms = int(time.time() * 1000) + max(3000, 3 * window_ms)
    reserved = set()
    for ms in range(first_ms, first_ms + window_ms):
        name = datetime.fromtimestamp(ms // 1000).strftime("%Y-%m-%d_%H-%M-%S-") + f"{ms % 1000:03d}"
        folder = root / name
        folder.mkdir()
        (folder / "stream.bin").write_bytes(b"existing stream")
        (folder / "index.bin").write_bytes(b"existing index")
        reserved.add(name)
    delay = first_ms / 1000 + .05 - time.time()
    if delay > 0:
        time.sleep(delay)
    with ThreadPoolExecutor(len(CASES)) as pool:
        list(pool.map(lambda case: run_case(server, shared, case), CASES))
    altered = [name for name in sorted(reserved)
               if (root/name/"stream.bin").read_bytes() != b"existing stream"
               or (root/name/"index.bin").read_bytes() != b"existing index"]
    fresh = [f for f in root.iterdir() if f.name not in reserved]
    collided = [f.name for f in fresh if f.name.rsplit("-", 1)[0] in reserved]
    actual = Counter(map(signature, fresh))
    if not altered and not collided:
        raise RuntimeError("The timed control missed its reserved timestamp window")
    return dict(cases=CASES, reserved=len(reserved), changed_reservations=altered,
                expected_sessions=expected.total(), fresh_sessions=len(fresh), known_collision_claims=collided,
                missing_session_signatures=list((expected-actual).elements()),
                unexpected_session_signatures=list((actual-expected).elements()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("stock","fixed","out","harness"):
        parser.add_argument(key, type=lambda s: Path(s).resolve())
    parser.add_argument("--window-ms", type=int, default=1000,
                        help="Reserve a longer timestamp interval for slower Debug startup")
    args = parser.parse_args()
    if args.window_ms <= 0:
        parser.error("--window-ms must be positive")
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        args.out.mkdir(parents=True, exist_ok=False)
        rows = {name: check(server, args.out/name, args.window_ms)
                for name,server in (("stock",args.stock),("fixed",args.fixed))}
        (args.out/"summary.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        if not rows["stock"]["changed_reservations"]:
            raise RuntimeError("Stock did not reproduce the overwrite")
        fixed = rows["fixed"]
        if fixed["changed_reservations"] or fixed["missing_session_signatures"] or fixed["unexpected_session_signatures"]:
            raise RuntimeError("Corrected sessions differ from isolated native recordings")
        print(json.dumps(rows))
