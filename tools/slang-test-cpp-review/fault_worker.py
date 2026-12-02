"""Native test-server protocol double used by the public-CLI supervision controls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

root = Path(os.environ["SLANG_FAULT_DIR"])
mode = os.environ["SLANG_FAULT_MODE"]
with (root / "workers.txt").open("a") as out:
    print(os.getpid(), file=out)
if mode in ("death", "orphan"):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                             start_new_session=os.name == "posix" and os.environ.get("SLANG_FAULT_DETACH") == "1")
    with (root / "children.txt").open("a") as out:
        print(child.pid, file=out)
if mode == "write":
    time.sleep(120)
stream = sys.stdin.buffer
while True:
    line = stream.readline()
    if not line:
        break
    length = int(line.split(b":", 1)[1])
    if stream.readline() != b"\r\n":
        sys.exit(12)
    call = json.loads(stream.read(length))
    if call["method"] == "quit":
        if mode in ("stderr-sequence", "stderr-burst-late"):
            if mode == "stderr-burst-late":
                sys.stderr.buffer.write(b"!" * 262144)
            sys.stderr.buffer.write(b"native quit diagnostic\n")
            sys.stderr.buffer.flush()
        if mode == "bulk-late-noise":
            sys.stdout.buffer.write(b"!" * 262144)
            sys.stdout.buffer.flush()
        if mode == "slow-shutdown":
            time.sleep(3)
        if mode == "late-noise":
            sys.stdout.buffer.write(b"unexpected unframed bytes after the last result\n")
            sys.stdout.buffer.flush()
        if mode == "bad-shutdown":
            os._exit(37)
        if mode == "shutdown-hang":
            time.sleep(120)
        break
    rid = call["id"]
    signal_file = root / "at-request"
    signal_file.write_text(str(rid))
    if mode == "death" or (mode == "cancel" and rid == 2):
        time.sleep(120)
    if mode in ("loss", "orphan") and rid == 4:
        os._exit(37)
    if mode == "repeat-loss":
        os._exit(37)
    if mode == "hang":
        time.sleep(120)
    if mode == "noise":
        sys.stdout.buffer.write(b"tool printed to stdout\r\n\r\n")
        sys.stdout.buffer.flush()
        time.sleep(120)
    if mode == "truncated":
        sys.stdout.buffer.write(b"Content-Length: 4096\r\n\r\n{")
        sys.stdout.buffer.flush()
        sys.exit(38)
    if mode == "oversize":
        sys.stdout.buffer.write(b"Content-Length: 999999999\r\n\r\n")
        sys.stdout.buffer.flush()
        time.sleep(120)
    if mode == "stderr":
        sys.stderr.buffer.write(b"bounded-diagnostic " * 16384)
        sys.stderr.buffer.flush()
    if mode in ("stderr-sequence", "stderr-failed"):
        sys.stderr.buffer.write(f"direct native request {rid}\n".encode())
        sys.stderr.buffer.flush()
    code = 1 if mode in ("expected", "cancel", "stderr-failed") and rid == 1 else 4 if mode == "skip" else 0
    # Match the native unit reporter's SLANG_OK, SLANG_FAIL and SLANG_E_NOT_AVAILABLE.
    native_result = {0: 0, 1: 0x80004005 - 2**32, 4: 0x82000007 - 2**32}[code]
    if mode in ("contradictory-pass", "contradictory-skip") or (mode == "contradictory-once" and rid == 1):
        native_result = 0x80004005 - 2**32
        code = 4 if mode == "contradictory-skip" else 0
    result = dict(stdOut="", stdError="", debugLayer="", result=native_result, returnCode=code)
    if mode == "malformed":
        del result["returnCode"]
    response = dict(jsonrpc="2.0", id=rid + int(mode == "wrong-id"), result=result)
    if mode.startswith("contradictory-"):
        with (root / "sent-replies.jsonl").open("a", encoding="utf-8") as sent:
            print(json.dumps(response), file=sent)
    body = json.dumps(response).encode()
    sys.stdout.buffer.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
    sys.stdout.buffer.flush()
