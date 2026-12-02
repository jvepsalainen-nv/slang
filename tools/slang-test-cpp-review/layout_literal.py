"""Locate the declaration pointer in the retained embed-downstream-ir-spirv module."""
import argparse
import hashlib
import json
from pathlib import Path
import struct


def target_payload(data):
    def child(parent, tag):
        size = struct.unpack_from("<I", data, parent + 4)[0]
        end = parent + 8 + size
        pos = parent + 16
        matches = []
        while pos < end:
            kind, length = struct.unpack_from("<4sI", data, pos)
            assert pos + 8 + length <= end <= len(data)
            if kind == tag or (kind == b"LIST" and data[pos+8:pos+12] == tag):
                matches.append(pos)
            pos = (pos + 8 + length + 7) & ~7
        assert len(matches) == 1, (tag, matches)
        return matches[0]

    assert data[:4] == b"RIFF" and data[8:12] == b"SLmc"
    array = child(0, b"arry")
    ir_list = child(array, b"ir  ")
    chunk = child(ir_list, b"ir  ")
    assert data[chunk:chunk+4] == b"ir  "
    return chunk + 8, struct.unpack_from("<I", data, chunk+4)[0]


def declaration_pointers(data):
    base, size = target_payload(data)
    blob = memoryview(data)[base:base+size]

    def field(fmt, pos):
        return struct.unpack_from(fmt, blob, pos)[0]

    def pointer(pos):
        rel = field("<i", pos)
        assert rel and 0 <= pos + rel < size
        return pos + rel

    def array(pos, fmt):
        start = pointer(pos)
        count = field("<I", start-4)
        end = start + count * struct.calcsize(fmt)
        assert end <= size
        return start, list(struct.iter_unpack(fmt, blob[start:end]))

    assert blob[:16] == b"\xabfossil 100\xbb\r\n\x1a\n" and field("<Q", 16) == size
    info = pointer(28)
    assert field("<Q", info) == 2  # IRModuleInfo.serializationVersion
    module = pointer(info+12)  # version, fullVersion, module
    table = module + 16  # serialized name and 8-byte-aligned module version
    _, instructions = array(table, "<II")
    _, operands = array(table+12, "<q")
    start, literals = array(table+24, "<Q")
    # Stable names in slang-ir-insts-stable-names.lua. The writer emits one
    # word for each bool, integer, float or pointer literal in instruction order.
    literal_ops = [(i, op) for i, (op, _) in enumerate(instructions) if op in (146, 147, 148, 149)]
    assert len(literal_ops) == len(literals)
    pointers = {inst: (ordinal, []) for ordinal,(inst,op) in enumerate(literal_ops) if op == 149}
    cursor = 0
    for i, (op, count) in enumerate(instructions):
        refs = operands[cursor:cursor + count + 1]
        assert len(refs) == count + 1 and refs[0][0] not in pointers
        for n, (ref,) in enumerate(refs[1:]):
            if ref in pointers:
                pointers[ref][1].append(dict(instruction=i, stable_opcode=op, operand=n))
        cursor += count + 1
    assert cursor == len(operands)
    result = []
    for inst, (ordinal, uses) in pointers.items():
        assert len(uses) == 1 and uses[0]["stable_opcode"] == 361 and uses[0]["operand"] == 0
        result.append(dict(target_ir_offset=base, target_ir_bytes=size, pointer_instruction=inst,
                           literal_index=ordinal, file_offset=base+start+ordinal*8, uses=uses))
    return result


def declaration_pointer(data):
    [pointer] = declaration_pointers(data)
    return pointer


def compare(paths):
    rows = []
    for path in paths:
        data = path.read_bytes()
        evidence = declaration_pointer(data)
        pos = evidence["file_offset"]
        rows.append(dict(module=path.name, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                         pointer_bytes=data[pos:pos+8].hex(), **evidence,
                         sha256_with_pointer_zeroed=hashlib.sha256(data[:pos]+bytes(8)+data[pos+8:]).hexdigest()))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modules", nargs="+", type=Path)
    print(json.dumps(compare(parser.parse_args().modules), indent=2))
