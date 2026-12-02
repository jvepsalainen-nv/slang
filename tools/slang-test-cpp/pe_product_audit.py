"""Compare saved Windows test programs after accounting for explicitly located PE metadata."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct


def identify(image, *, dll=False):
    pe, = struct.unpack_from("<I", image, 60)
    if image[:2] != b"MZ" or image[pe:pe+4] != b"PE\0\0":
        raise ValueError("Invalid PE image")
    sections, = struct.unpack_from("<H", image, pe+6)
    optional_size, = struct.unpack_from("<H", image, pe+20)
    optional = pe+24
    magic, = struct.unpack_from("<H", image, optional)
    if magic not in (0x10b,0x20b):
        raise ValueError("Unsupported optional header")
    directory = optional+(96 if magic==0x10b else 112)
    count, = struct.unpack_from("<I", image, directory-4)
    if count<=6 or directory+7*8>optional+optional_size:
        raise ValueError("Missing data directories")
    ranges=[]
    for i in range(sections):
        entry=optional+optional_size+i*40
        rva,size,offset=struct.unpack_from("<III",image,entry+12)
        if offset+size>len(image):
            raise ValueError("Truncated section")
        ranges.append((rva,size,offset))

    def file_offset(rva, length):
        for start,size,offset in ranges:
            if start<=rva and rva+length<=start+size:
                return offset+rva-start
        raise ValueError(f"Unmapped RVA {rva}")

    fields=[("COFF timestamp",pe+8,4)]
    debug_rva,debug_size=struct.unpack_from("<II",image,directory+6*8)
    if debug_size:
        begin=file_offset(debug_rva,debug_size)
        if debug_size%28:
            raise ValueError("Incomplete debug directory")
        for i in range(0,debug_size,28):
            fields.append(("debug directory timestamp",begin+i+4,4))
    export_rva,export_size=struct.unpack_from("<II",image,directory)
    if export_size:
        start=file_offset(export_rva,40)
        name_rva,=struct.unpack_from("<I",image,start+12)
        offset=file_offset(name_rva,1)
        # Restrict normalization to the Slang temporary filename in the export
        # directory's image-name field. Other strings and symbols stay significant.
        extension = b"dll" if dll else b"exe"
        match=re.match(rb"sla[0-9a-fA-F]{1,4}\.tmp\."+extension+rb"\x00",image[offset:offset+32])
        if match:
            fields.append(("export temporary image name",offset,len(match[0])-1))
    normalized=bytearray(image)
    evidence=[]
    for name,start,length in fields:
        original=image[start:start+length]
        normalized[start:start+length]=bytes(length)
        evidence.append(dict(field=name,offset=start,original_hex=original.hex()))
    return dict(raw_sha256=hashlib.sha256(image).hexdigest(),
                normalized_sha256=hashlib.sha256(normalized).hexdigest(),fields=evidence)


def audit(capture):
    reference=json.loads((capture/"summary.json").read_bytes())
    comparisons={}
    for name in reference["producers"]:
        images=[]
        for i,run in enumerate(reference["runs"]):
            item=identify((capture/f"{i}-{run['runner']}"/name).read_bytes())
            if item["raw_sha256"]!=run["images"][name]["raw"]:
                raise ValueError(f"Saved program changed: {name}")
            images.append(item)
        comparisons[name]=dict(images=images,equal_after_metadata=len({i["normalized_sha256"] for i in images})==1)
    return comparisons


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    comparisons=audit(args.capture)
    args.output.write_text(json.dumps(comparisons,indent=2))
    print(sum(r["equal_after_metadata"] for r in comparisons.values()),"of",len(comparisons),
          "identical after PE metadata normalization")
