"""Examine retained mismatches with exact path normalization and the frozen native module reader."""
import argparse
from collections import Counter
import difflib
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile

from pe_product_audit import identify


def sha(data):
    return hashlib.sha256(data).hexdigest()


def normalize(data,paths):
    for path,tag in paths:
        for form in (json.dumps(str(path))[1:-1],str(path),path.as_posix()):
            data=data.replace(form.encode(),tag)
    return data


def spirv(blob,paths):
    if len(blob)%4 or blob[:4]!=b"\x03\x02#\x07":
        return None
    instructions=[blob[:20]]
    i=20
    # Normalize only literal strings in debug instructions with known operand layout.
    prefix={4:0,5:4,6:8,7:4,330:0}
    while i<len(blob):
        word,=struct.unpack_from("<I",blob,i)
        count,code=word>>16,word&0xffff
        if not count or i+4*count>len(blob):return None
        payload=blob[i+4:i+4*count]
        if code in prefix:
            cut=prefix[code]
            literal=payload[cut:].rstrip(b"\0")
            normalized=normalize(literal,paths)+b"\0"
            payload=payload[:cut]+normalized+b"\0"*((-len(normalized))%4)
        instructions.append(struct.pack("<I",((len(payload)//4+1)<<16)|code)+payload)
        i+=4*count
    return b"".join(instructions)


def dump(compiler,blob,root,paths):
    (root/"input.slang-module").write_bytes(blob)
    try:
        result=subprocess.run([compiler,"-dump-module","input.slang-module"],cwd=root,capture_output=True,timeout=60)
    except subprocess.TimeoutExpired as error:
        return dict(exit=None, timeout_s=error.timeout, diagnostic="native module reader timed out")
    content=normalize(result.stdout+b"\0"+result.stderr,paths)
    return dict(exit=result.returncode,output_sha256=sha(content),bytes=len(content))


def source_byte_dump(text, fixture):
    """Decode the exact native 16-column source initializer and locate the staged path."""
    data = bytes.fromhex(text.replace(b"0x", b"").replace(b",", b"").decode("ascii"))
    lines = [b"".join(b"0x%02x, " % value for value in data[pos:pos+16])
             for pos in range(0, len(data), 16)]
    if b"\r\n".join(lines) + b"\r\n" != text or data[:4] != b"RIFF":
        raise ValueError("Unexpected Windows source initializer")
    path = str(fixture).encode("utf-8")
    pos = data.find(path)
    if pos < 0 or data.count(path) != 1:
        raise ValueError("Expected one exact staged path in the module")
    return dict(binary_sha256=sha(data), binary_bytes=len(data), path_offset=pos,
                original_path=str(fixture), normalized_sha256=sha(data[:pos]+b"<FIXTURE>"+data[pos+len(path):]))


def decode_dll_dump(text):
    """Check the complete native getOutput envelope, dump length, signed-char hash and ASCII column."""
    lines = text.split(b"\r\n")
    if lines[:4] != [b"result code = 0", b"standard error = {", b"}", b"standard output = {"] or lines[-3:] != [b"--END--", b"}", b""]:
        raise ValueError("Unexpected native dump envelope")
    header = re.fullmatch(rb"--START-- (\d+) (-?\d+)", lines[4])
    if not header:
        raise ValueError("Missing length or checksum")
    size, declared_checksum = map(int, header.groups())
    if lines[4] != b"--START-- %d %d" % (size, declared_checksum) or len(lines[5:-3]) != (size+23)//24:
        raise ValueError("Unexpected native dump layout")
    image = bytearray()
    printable = bytes(b if 32 <= b < 128 else ord(".") for b in range(256))
    for line in lines[5:-3]:
        chunk = bytes.fromhex(line[:48].decode("ascii"))
        if len(chunk) != min(24, size-len(image)) or line != b"%-48s " % chunk.hex().encode("ascii") + chunk.translate(printable):
            raise ValueError("Inconsistent native hex and ASCII columns")
        image.extend(chunk)
    checksum = 0
    for value in memoryview(image).cast("b"):
        checksum = (65599 * checksum + value) & 0xFFFFFFFF
    if len(image) != size or checksum != (declared_checksum & 0xFFFFFFFF):
        raise ValueError("Native dump length or checksum mismatch")
    return bytes(image), declared_checksum


def dll_byte_dump(text):
    image, checksum = decode_dll_dump(text)
    return dict(native_checksum=checksum, image_bytes=len(image), **identify(image, dll=True))


def analyze(args):
    protocols=[json.loads((p/"protocol.json").read_text()) for p in (args.left,args.right,args.repeat) if p is not None]
    fixtures=[Path(p["fixture"]) for p in protocols]
    roots=[[(f,b"<FIXTURE>"),(Path(p["command"][0]).parent,b"<SDK_BIN>")] for p,f in zip(protocols,fixtures)]
    compiler=Path(protocols[0]["command"][0]).with_name("slangc.exe")
    audit=json.loads((args.audit/"summary.json").read_text())
    rows=[]
    for diff in audit["differences"]:
        path=diff["path"]
        files=[f/path for f in fixtures]
        if not all(f.is_file() for f in files[:2]):
            rows.append(dict(path=path,classification="presence difference",present=[f.is_file() for f in files]))
            continue
        files=[f for f in files if f.is_file()]
        data=[f.read_bytes() for f in files]
        a,b=data[:2]
        row=dict(path=path,raw_sha256=[sha(x) for x in data],bytes=list(map(len,data)),stock_repeats_differ=a!=data[2] if len(data)>2 else None)
        classified="unresolved"
        if path in ("tests/serialization/slang-glsl-module-generated.actual",
                    "tests/cpp-compiler/c-compile-pass-through-shared-library.c.actual"):
            source_dump = path.endswith("slang-glsl-module-generated.actual")
            try:
                details = [source_byte_dump(x,fixture) if source_dump else dll_byte_dump(x)
                           for x,fixture in zip(data,fixtures)]
            except (ValueError, struct.error) as error:
                row["decode_diagnostic"] = str(error)
            else:
                row["decoded"] = details
                if details[0]["normalized_sha256"] == details[1]["normalized_sha256"]:
                    classified = ("identical decoded module after fixture path substitution" if source_dump
                                  else "identical decoded DLL after PE metadata normalization")
        elif path.endswith(".slang-module"):
            if path.startswith("tests/ray-tracing-2/") and path.endswith("-cache.slang-module"):
                from blocking_outputs import module_sdk_paths
                try:
                    evidence = module_sdk_paths(path, fixtures[:2], [paths[1][0] for paths in roots[:2]])
                except (ValueError, AssertionError, UnicodeError, IndexError, OSError, struct.error) as error:
                    row["dependency_diagnostic"] = str(error)
                else:
                    row.update(evidence)
                    classified = evidence["classification"]
            if classified=="unresolved":
                dumps=[dump(compiler,x,args.out,p) for x,p in zip(data,roots)]
                row["native_dump"]=dumps
                if dumps[0]["exit"]==0 and dumps[0]==dumps[1]:
                    classified="equivalent native module dump"
        elif a[:4]==b"\x03\x02#\x07":
            normalized=[spirv(x,p) for x,p in zip(data,roots)]
            row["normalized_spirv_sha256"]=[sha(x) if x else None for x in normalized]
            if normalized[0] and normalized[0]==normalized[1]:
                classified="identical SPIR-V after debug-path substitution"
        elif path.endswith(".zip"):
            contents=[]
            for file in files:
                with zipfile.ZipFile(file) as z:
                    contents.append({n:sha(z.read(n)) for n in z.namelist()})
            row["zip_entries"]=contents
            if contents[0]==contents[1]:
                classified="identical zip entries"
        elif max(map(len,data))<=8*1024**2 and not any(b"\0" in x for x in data):
            normalized=[normalize(x,p).replace(b"\r\n",b"\n") for x,p in zip(data,roots)]
            if normalized[0]==normalized[1]:
                classified="identical text after fixture and SDK path substitution"
            else:
                x,y=[v.decode("utf-8",errors="replace").splitlines() for v in normalized[:2]]
                # Limit diagnostic samples. Large compiler messages can occupy one line.
                row["sample_diff"]=[line[:300] for line in list(difflib.unified_diff(x,y,n=0))[:12]]
        if classified=="unresolved" and len(data)>2 and b==data[2]:
            classified="matches independent stock bytes"
        row["classification"]=classified
        rows.append(row)
    summary=dict(arms=[p.name for p in (args.left,args.right,args.repeat) if p is not None],counts=dict(Counter(r["classification"] for r in rows)),rows=rows)
    (args.out/"summary.json").write_text(json.dumps(summary,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("left","right","repeat","audit","out","harness"):
        p.add_argument(name,type=lambda s:Path(s).resolve())
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        analyze(args)
