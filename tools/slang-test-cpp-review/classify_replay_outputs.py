"""Classify residual retained-file differences from the corrected eight-core default run."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from layout_literal import declaration_pointers
from triage_outputs import normalize


def sha(data):
    return hashlib.sha256(data).hexdigest()


def classify(name, roots, fingerprints):
    files = [root/name for root in roots]
    data = [p.read_bytes() for p in files]
    row = dict(path=name, sha256=list(map(sha,data)))
    if name in fingerprints:
        owners = fingerprints[name]["producers"]
        row["stock_reference_producers"] = [[k for k,v in owners.items() if v == sha(raw)] for raw in data]
        assert all(row["stock_reference_producers"])
        row["classification"] = "both match isolated stock producers"
    elif "warped-sampling-1d.slang." in name:
        values = [b.decode().splitlines() for b in data]
        assert values[0][0] == values[1][0] == "type: float" and values[0][3:] == values[1][3:]
        row["first_two_floats"] = [v[1:3] for v in values]
        row["within_native_range"] = [-.999 <= float(v[1]) <= -.940 and .940 <= float(v[2]) <= .999 for v in values]
        row["classification"] = "two shader float values differ"
    elif "legalize-defuse-no-zero-init" in name:
        values = [b.decode().splitlines() for b in data]
        assert all(len(v)==9 and v[0]=="type: float" and list(map(float,v[1:5]))==[0,1,2,3] for v in values)
        row["classification"] = "only unchecked array elements differ"
        row["buffers"] = values
    else:
        if name.endswith(".zip"):
            with zipfile.ZipFile(files[0]) as a, zipfile.ZipFile(files[1]) as b:
                assert a.namelist()==b.namelist()
                different = [n for n in a.namelist() if a.read(n)!=b.read(n)]
                [member] = different
                assert member.endswith(".slang-module")
                data=[a.read(member), b.read(member)]
                row["different_archive_member"] = member
        if name.endswith("emit-source-map.zip"):
            probes = [declaration_pointers(raw) for raw in data]
            assert probes[0]==probes[1] and len(probes[0])==2
            cleaned = list(map(bytearray,data))
            for pointer in probes[0]:
                offset = pointer["file_offset"]
                for buf in cleaned:
                    buf[offset:offset+8] = bytes(8)
            row["serialized_pointers"] = probes[0]
            row["classification"] = "two high-level declaration pointers in target IR"
        elif "obfuscated" in name:
            cleaned=[normalize(raw,[(root,b"<FIXTURE>")]) for raw,root in zip(data,roots)]
            row["classification"] = "module bytes agree after exact fixture-path substitution"
        else:
            raise ValueError(f"Unclassified {name}")
        assert cleaned[0]==cleaned[1],name
        row["normalized_sha256"] = sha(cleaned[0])
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence",type=Path)
    parser.add_argument("out",type=Path)
    args = parser.parse_args()
    roots = [Path(json.loads((args.evidence/f"matched-default-8-{side}/protocol.json").read_bytes())["fixture"])
             for side in ("stock","prototype")]
    ref = (Path(__file__).resolve().parents[1] / "slang-test-cpp" / "review")/"outputs/default-control/single-writers.json"
    fingerprints = json.loads(ref.read_bytes())
    rows = json.loads((args.evidence/"default-triage/summary.json").read_bytes())["rows"]
    result = [classify(r["path"],roots,fingerprints) for r in rows if r["classification"]=="unresolved"]
    args.out.write_text(json.dumps(result,indent=2)+"\n")
