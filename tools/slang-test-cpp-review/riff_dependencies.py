"""Verify Slang module bytes across SDK roots of different lengths in the RIFF fdep list."""

import hashlib
import os
from pathlib import Path
import re
import struct


def canonical_module(module, sdk):
    """Rebuild only dependency-path chunks and the length/alignment fields that contain them."""
    data = module.read_bytes()
    sdk = sdk.resolve(strict=True)
    prefix = Path(os.path.relpath(sdk, module.parent.resolve(strict=True))).as_posix().encode() + b"/"
    sources = {}

    def chunk(offset, limit, parents):
        if offset + 8 > limit:
            raise ValueError("Truncated RIFF chunk header")
        kind, length = struct.unpack_from("<4sI", data, offset)
        end = offset + 8 + length
        if end > limit:
            raise ValueError("RIFF chunk exceeds its parent")
        payload = data[offset + 8:end]
        if kind in (b"RIFF", b"LIST"):
            if len(payload) < 4:
                raise ValueError("Missing RIFF list tag")
            parents = (*parents, payload[:4])
            if length != 4:
                if length < 16 or payload[4:8] != bytes(4):
                    raise ValueError("Invalid Slang RIFF list alignment")
                content = bytearray(payload[:8])
                pos = offset + 16
                while True:
                    child, stop = chunk(pos, end, parents)
                    content.extend(child)
                    if stop == end:
                        break
                    pos = (stop + 7) & ~7
                    if pos >= end or any(data[stop:pos]):
                        raise ValueError("Unexpected RIFF padding")
                    content.extend(bytes((-len(content)) % 8))
                payload = content
        elif kind == b"str " and parents == (b"SLmc", b"SLml", b"smod", b"fdep") and payload.startswith(prefix):
            relative = payload[len(prefix):].decode("utf-8")
            if not re.fullmatch(r"slang-standard-module-[\w.-]+/(?:[\w.-]+/)*[\w.-]+\.slang", relative):
                raise ValueError(f"Unverified dependency {relative}")
            dependency = (sdk / relative).resolve(strict=True)
            if not dependency.is_relative_to(sdk) or dependency != (module.parent / payload.decode()).resolve(strict=True):
                raise ValueError(f"Dependency escapes the verified SDK at {relative}")
            sources[relative] = hashlib.sha256(dependency.read_bytes()).hexdigest()
            payload = b"<SDK>/" + relative.encode()
        return struct.pack("<4sI", kind, len(payload)) + payload, end

    if data[:4] != b"RIFF" or data[8:12] != b"SLmc":
        raise ValueError("Expected a complete Slang RIFF module")
    canonical, end = chunk(0, len(data), ())
    if end != len(data) or not sources:
        raise ValueError("Unexpected trailing bytes or no verified Slang standard dependencies")
    return canonical, sources


def compare(name, roots, sdks):
    a, b = [canonical_module(root / name, sdk) for root, sdk in zip(roots, sdks, strict=True)]
    if a != b:
        raise ValueError(f"RIFF contents or SDK dependencies differ in {name}")
    return dict(classification="identical RIFF contents after verified SDK dependency relocation",
                normalized_sha256=hashlib.sha256(a[0]).hexdigest(), standard_module_sources=a[1])


if __name__ == "__main__":
    import argparse
    import json

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sweep", type=Path)
    p.add_argument("row", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    row = json.loads(args.row.read_bytes())
    prefix = f"{row['cfg'].lower()}-default-{row['cores']}c-{row['cores']}s-"
    audited = {}
    for side in ("prototype", "scheduled"):
        detail = args.sweep / "audit" / args.row.stem / f"stock-vs-{side}-fixture-comparison.json"
        protocols = [json.loads((args.sweep / "arms" / (prefix + k) / "protocol.json").read_bytes())
                     for k in ("stock", side)]
        roots = [Path(p["fixture"]) for p in protocols]
        sdks = [Path(p["command"][0]).parent for p in protocols]
        audited[side] = {
            entry["path"]: compare(entry["path"], roots, sdks)
            for entry in json.loads(detail.read_bytes())["detail"]
            if entry["classification"] == "unresolved" and entry["path"].endswith("-cache.slang-module")
        }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(audited, indent=2) + "\n", encoding="utf-8")
