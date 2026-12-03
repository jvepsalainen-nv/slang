"""Verify three metadata differences seen in the blocking-input trial."""
import hashlib
import os
from pathlib import Path
import re
import struct
from pe_product_audit import identify
from riff_dependencies import compare as compare_riff_dependencies
from triage_outputs import decode_dll_dump, spirv


def sha(data):
    return hashlib.sha256(data).hexdigest()


def module_sdk_paths(name, roots, sdks):
    cleaned = []
    sources = []
    for root, sdk in zip(roots, sdks):
        module = root / name
        prefix = Path(os.path.relpath(sdk, module.parent)).as_posix().encode() + b"/"
        data = module.read_bytes()
        pattern = re.escape(prefix) + rb"(slang-standard-module-[\w.\-/]+?\.slang)"
        matches = list(re.finditer(pattern, data))
        if not matches or data.count(prefix) != len(matches):
            return compare_riff_dependencies(name, roots, sdks)
        sources.append({m[1].decode(): sha((sdk/m[1].decode()).read_bytes()) for m in matches})
        cleaned.append(data.replace(prefix, b"<SDK>/"))
    if sources[0] != sources[1] or cleaned[0] != cleaned[1]:
        return compare_riff_dependencies(name, roots, sdks)
    return dict(classification="identical module after verified SDK-relative source paths",
                standard_module_sources=sources[0], normalized_sha256=sha(cleaned[0]))


def debug_identifier(data):
    ext_sets = set()
    strings = {}
    identifiers = []
    pos = 20
    while pos < len(data):
        instruction, = struct.unpack_from("<I", data, pos)
        size, opcode = instruction >> 16, instruction & 0xffff
        if size == 0 or pos + size * 4 > len(data):
            raise ValueError("Invalid SPIR-V instruction")
        words = struct.unpack_from(f"<{size - 1}I", data, pos + 4)
        literal = data[pos+8:pos+4*size].rstrip(b"\0")
        if opcode == 11 and literal == b"NonSemantic.Shader.DebugInfo.100":
            ext_sets.add(words[0])
        elif opcode == 7:
            strings[words[0]] = (pos+8, literal)
        elif opcode == 12 and len(words) == 6 and words[2] in ext_sets and words[3] == 105:
            identifiers.append(words[4])
        pos += size * 4
    if len(identifiers) != 1 or identifiers[0] not in strings:
        raise ValueError("Missing or ambiguous DebugBuildIdentifier")
    offset, value = strings[identifiers[0]]
    if not re.fullmatch(rb"[0-9a-f]{40}", value):
        raise ValueError("Invalid build identifier")
    return offset, value


def debug_outputs(name, roots, sdks):
    # Both files must name the same build. Check the only differing ID through
    # its actual extended instruction, then compare every byte of both files.
    main = name.removesuffix(".spv").removesuffix(".dbg") + ".spv"
    debug = main.removesuffix(".spv") + ".dbg.spv"
    pairs = []
    for root, sdk in zip(roots, sdks):
        results = []
        for path in (main, debug):
            data = (root/path).read_bytes()
            offset, value = debug_identifier(data)
            replaced = data[:offset] + b"0"*len(value) + data[offset+len(value):]
            cleaned = spirv(replaced, [(root,b"<FIXTURE>"), (sdk,b"<SDK_BIN>")])
            if cleaned is None:
                raise ValueError(f"Invalid SPIR-V in {path}")
            results.append((value.decode(), sha(cleaned)))
        if results[0][0] != results[1][0]:
            raise ValueError("Shader and separate debug data have different identifiers")
        pairs.append(results)
    if [v[1] for v in pairs[0]] != [v[1] for v in pairs[1]]:
        raise ValueError("Additional shader or debug differences")
    return dict(classification="matching shader and debug pair after paths and linked build identifier",
                build_ids=[p[0][0] for p in pairs],
                normalized_sha256={main:pairs[0][0][1], debug:pairs[0][1][1]})


def single_export_layout(image, *, dll=False):
    info = identify(image, dll=dll)
    fields = {m["field"]:m for m in info["fields"]}
    name = fields["export temporary image name"]
    start = name["offset"]
    module = bytes.fromhex(name["original_hex"])
    pe, = struct.unpack_from("<I", image, 60)
    opt = pe + 24
    directory = opt + (112 if struct.unpack_from("<H", image, opt)[0] == 0x20b else 96)
    rva, size = struct.unpack_from("<II", image, directory)
    optional_size, = struct.unpack_from("<H", image, pe+20)
    section_count, = struct.unpack_from("<H", image, pe+6)
    for i in range(section_count):
        entry = opt + optional_size + i*40
        section_rva, length, offset = struct.unpack_from("<III", image, entry+12)
        if section_rva <= rva and rva+size <= section_rva+length:
            base = offset + rva-section_rva
            break
    else:
        raise ValueError("Missing export section")
    name_rva, ordinal, funcs, names, func_table, name_table, ord_table = struct.unpack_from("<7I", image, base+12)
    if (funcs, names, start-base, func_table-rva, name_table-rva, ord_table-rva) != (1,1,50,40,44,48):
        raise ValueError("Unexpected single-export layout")
    symbol_rva, = struct.unpack_from("<I", image, base+44)
    symbol_start = start+len(module)+1
    if name_rva-rva != start-base or symbol_rva-rva != symbol_start-base:
        raise ValueError("Unexpected export string reference")
    tail = image[symbol_start:base+size]
    symbol = tail.split(b"\0", 1)[0]
    if not symbol or tail != symbol + bytes(len(tail)-len(symbol)) or len(tail) == len(symbol):
        raise ValueError("Unexpected export name or padding")
    # Canonicalize only timestamps and the two adjacent strings plus their RVA.
    # Every remaining byte, including export function RVA, stays in the hash.
    cleaned = bytearray(image)
    for label in ("COFF timestamp", "debug directory timestamp"):
        field = fields[label]["offset"]
        cleaned[field:field+4] = bytes(4)
    struct.pack_into("<I", cleaned, base+44, name_rva+1)
    cleaned[start:base+size] = b"\0" + symbol + bytes(base+size-start-len(symbol)-1)
    return dict(normalized_sha256=sha(cleaned), module=module.decode(), symbol=symbol.decode(),
                ordinal=ordinal, export_rva=rva, export_size=size)


def exported_dll(name, roots):
    layouts = []
    for root in roots:
        image, checksum = decode_dll_dump((root/name).read_bytes())
        layouts.append(dict(checksum=checksum, raw_sha256=sha(image), **single_export_layout(image, dll=True)))
    if layouts[0]["normalized_sha256"] != layouts[1]["normalized_sha256"]:
        raise ValueError("DLL differs beyond the verified PE metadata")
    return dict(classification="identical decoded DLL after temporary export name and RVA adjustment",
                layouts=layouts)
