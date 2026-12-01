"""Replay a native unit RPC in isolation and preserve protocol frames and stray stdout."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from host_lock import local_experiment


def frame(call):
    payload = json.dumps(call, separators=(",", ":")).encode()
    return f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload


def analyze_wire(data):
    cursor = 0
    replies, outside = [], []
    while cursor < len(data):
        match = re.search(rb"Content-Length:\s*([0-9]+)\r\n\r\n", data[cursor:], re.I)
        if not match:
            outside.append(data[cursor:])
            break
        if match.start():
            outside.append(data[cursor:cursor + match.start()])
        start = cursor + match.end()
        end = start + int(match[1])
        message = json.loads(data[start:end])
        replies.append({"id": message.get("id"), "result": message.get("result")})
        cursor = end
    raw = b"".join(outside)
    return dict(replies=replies, unframed_bytes=len(raw), first_unframed=raw[:150].decode(errors="replace"),
                spirv_header=b"; SPIR-V" in raw, invalid_instruction=b"OpConvertSToF" in raw)


def capture(directory, binary, case):
    env = os.environ.copy()
    env["PATH"] = str(binary.parent) + os.pathsep + env.get("PATH", "")
    for key in ("DIE", "GARBLE", "KILL"):
        env.pop(f"SLANG_TEST_SERVER_{key}_ON_REQUEST", None)
    calls = [{"jsonrpc":"2.0", "id":1, "method":"unitTest", "params":{
        "enableDebugLayers":False, "enabledApis":247, "moduleName":"slang-unit-test-tool", "testName":case}},
        {"jsonrpc":"2.0", "id":2, "method":"quit", "params":{}}]
    (directory / (case+".requests.json")).write_text(json.dumps(calls, indent=2))
    cmd = [str(binary), "-parent-pid", str(os.getpid())]
    result = subprocess.run(cmd, input=b"".join(map(frame,calls)), capture_output=True, env=env, timeout=120)
    (directory / (case+".stdout.log")).write_bytes(result.stdout)
    (directory / (case+".stderr.log")).write_bytes(result.stderr)
    record = dict(case=case, exit_code=result.returncode, **analyze_wire(result.stdout))
    (directory / (case+".wire.json")).write_text(json.dumps(record, indent=2))
    if not any(r["id"]==1 for r in record["replies"]):
        raise RuntimeError(f"No native unit reply for {case}")


def run(root, binary):
    from parallel_study import measure
    directory = root / "worker-stdout"
    directory.mkdir()
    with local_experiment():
        fixture = root / "matched-docs/fixtures-1-B8"
        (directory/"protocol.json").write_text(json.dumps(dict(
            binary=str(binary), sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
            fixture=str(fixture), fresh_worker_per_case=True, injected_faults=False,
            transport="framed JSON-RPC on stdin/stdout, independently captured process stderr",
            expected="utf8Decode returns its unit result with no stray stdout. The validation unit may write rejected SPIR-V outside a valid reply."), indent=2))
        for case in ("utf8Decode", "ValidateWithDownstreamCompiler"):
            cmd = [sys.executable, str(Path(__file__).resolve()), "capture", str(directory), str(binary), case]
            metric, _ = measure(fixture, directory/(case+"-supervisor"), cmd)
            if metric["exit_code"]:
                raise RuntimeError(f"Native wire capture failed for {case}")


if __name__=="__main__":
    if sys.argv[1]=="capture":
        capture(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
