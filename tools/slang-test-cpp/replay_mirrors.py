"""Inspect timestamped native replay mirrors left by completed Windows suite runs."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

from archive_evidence import digest


def inspect(arm, directory, fixture, decoder):
    index = directory/"index.bin"
    stream = directory/"stream.bin"
    index_bytes = index.read_bytes() if index.exists() else None
    size = stream.stat().st_size if stream.exists() else None
    offsets = []
    issues = []
    if size is None:
        issues.append("missing stream")
    if index_bytes is not None:
        if len(index_bytes) % 8:
            issues.append("partial index entry")
        else:
            offsets = [offset for offset, in struct.iter_unpack("<Q", index_bytes)]
            if size is not None and any(offset >= size for offset in offsets):
                issues.append("indexed call starts outside stream")
            if any(a >= b for a,b in zip(offsets, offsets[1:])):
                issues.append("indexed calls out of order")
    command = [str(decoder), "--decode", str(directory)]
    try:
        proc = subprocess.run(command, capture_output=True, timeout=15)
        code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as e:
        code, stdout, stderr = None, e.stdout or b"", e.stderr or b""
        issues.append("decoder timed out")
    if code not in (0, None):
        issues.append("decoder exited unsuccessfully")
    text = stdout.decode("utf-8", errors="replace")
    messages = [line for line in text.splitlines() if
                re.search(r"<failed to read call header>|ERROR decoding call:|Unexpected type for signature:", line)]
    return dict(arm=arm, path=directory.relative_to(fixture).as_posix(), stream_bytes=size,
                stream_sha256=digest(stream) if stream.exists() else None, index_offsets=offsets,
                issues=issues, decoder_exit=code, decoder_messages=messages,
                stdout=text, stdout_sha256=hashlib.sha256(stdout).hexdigest(),
                stderr=stderr.decode("utf-8", errors="replace"))


def run(arms, out):
    out.mkdir(parents=True, exist_ok=False)
    summary = {}
    with gzip.open(out/"decoded.jsonl.gz","wt",encoding="utf-8") as raw:
        for protocol_file in arms:
            protocol = json.loads(protocol_file.read_bytes())
            decoder = Path(protocol["command"][0]).parent/"slang-replay.exe"
            identity = digest(decoder)
            if identity != protocol["runtime_binaries"][decoder.name]:
                raise ValueError(f"Native replay decoder changed since {protocol_file}")
            fixture = Path(protocol["fixture"])
            name = protocol_file.parent.name
            summary[name] = counts = {}
            for root in (".slang-replays", ".slang-replays-test", ".slang-replays-fs-test"):
                totals, issues = Counter(), Counter()
                for directory in sorted((fixture/root).iterdir()):
                    if not directory.is_dir() or not re.fullmatch(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d-\d{3}(?:-[0-9a-f]{8})?", directory.name):
                        continue
                    row = inspect(name,directory,fixture,decoder)
                    totals["sessions"] += 1
                    totals["indexed_calls"] += len(row["index_offsets"])
                    totals["sessions_with_decoder_messages"] += bool(row["decoder_messages"])
                    issues.update(row["issues"])
                    raw.write(json.dumps(row)+"\n")
                counts[root] = dict(totals=totals, issues=issues)
            counts["decoder_sha256"] = identity
            counts["fixture"] = str(fixture)
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("harness", type=Path)
    p.add_argument("protocols", type=Path, nargs="+")
    args = p.parse_args()
    sys.path.append(str(args.harness.resolve()))
    from host_lock import local_experiment
    with local_experiment():
        run(args.protocols, args.out)
