"""Compare complete serialized GLSL modules after relocating the staged glsl dependency."""

import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import struct


PRODUCT = Path("tests/serialization/slang-glsl-module-generated.actual")


def read_module(source, library):
    text = source.read_bytes()
    archive = bytes.fromhex(text.replace(b"0x", b"").replace(b",", b"").decode("ascii"))
    lines = (
        b"".join(b"0x%02x, " % c for c in archive[i : i + 16])
        for i in range(0, len(archive), 16)
    )
    if b"\r\n".join(lines) + b"\r\n" != text:
        raise ValueError(f"Unexpected C initializer in {source}")

    if (
        archive[:4] != b"RIFF"
        or struct.unpack_from("<I", archive, 4)[0] != len(archive) - 8
        or archive[8:32] != b"Scon" + bytes(4) + b"Shea" + struct.pack("<III", 4, 2, 0)
        or archive[32:36] != b"Sfil"
        or struct.unpack_from("<I", archive, 36)[0] != len(archive) - 40
    ):
        raise ValueError(f"Expected a single-file LZ4 Slang archive in {source}")
    compressed, size, name_size, file_type = struct.unpack_from("<4I", archive, 40)
    name = archive[56 : 56 + name_size]
    payload = archive[56 + name_size :]
    if (
        name != b"glsl.slang-module\0"
        or file_type != 1
        or len(payload) != compressed
        or not 0 < size < 100 * 1024**2
    ):
        raise ValueError(f"Unexpected file entry in {source}")
    output = ctypes.create_string_buffer(size)
    if library.LZ4_decompress_safe(payload, output, compressed, size) != size:
        raise ValueError(f"Invalid compressed module in {source}")
    return output.raw, hashlib.sha256(text).hexdigest()


def relocate(module, original, replacement):
    changed = 0

    def chunk(start, limit, parents):
        nonlocal changed
        if start + 8 > limit:
            raise ValueError("Incomplete chunk header")
        tag, size = struct.unpack_from("<4sI", module, start)
        end = start + 8 + size
        if end > limit:
            raise ValueError("Chunk exceeds its parent")
        body = module[start + 8 : end]
        if tag in (b"RIFF", b"LIST"):
            if size < 4:
                raise ValueError("Missing list type")
            if size > 4:
                if size < 16 or body[4:8] != bytes(4):
                    raise ValueError("Unexpected list alignment")
                children = bytearray(body[:8])
                pos = start + 16
                while True:
                    child, stop = chunk(pos, end, parents + (body[:4],))
                    children.extend(child)
                    if stop == end:
                        break
                    pos = (stop + 7) & ~7
                    if pos >= end or any(module[stop:pos]):
                        raise ValueError("Unexpected chunk padding")
                    children.extend(bytes((-len(children)) % 8))
                body = children
        elif parents == (b"smod", b"fdep") and tag == b"str " and body == original:
            changed += 1
            body = replacement
        return struct.pack("<4sI", tag, len(body)) + body, end

    result, end = chunk(0, len(module), ())
    if module[:4] != b"RIFF" or end != len(module) or changed != 1:
        raise ValueError(
            "Expected one staged glsl dependency in a complete RIFF module"
        )
    return result


def compare(fixtures, library):
    canonical = None
    results = []
    for fixture in fixtures:
        module, source_hash = read_module(fixture / PRODUCT, library)
        original = str(fixture / "glsl").encode("utf-8")
        if relocate(module, original, original) != module:
            raise ValueError(f"RIFF round trip failed for {fixture}")
        normalized = relocate(module, original, b"<FIXTURE>\\glsl")
        if canonical is not None and canonical != normalized:
            raise ValueError(f"Additional module differences at {fixture}")
        canonical = normalized
        results.append(
            dict(
                fixture=str(fixture),
                initializer_sha256=source_hash,
                module_bytes=len(module),
                module_sha256=hashlib.sha256(module).hexdigest(),
            )
        )
    return dict(
        normalized_module_sha256=hashlib.sha256(canonical).hexdigest(), inputs=results
    )


def load_library(path):
    library = ctypes.CDLL(str(path))
    library.LZ4_decompress_safe.argtypes = [
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
    ]
    library.LZ4_decompress_safe.restype = ctypes.c_int
    return library


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lz4_library", type=Path)
    parser.add_argument(
        "protocols",
        nargs="+",
        type=Path,
        help="Stock run protocol.json followed by comparison protocols from the same build",
    )
    args = parser.parse_args()
    roots = [Path(json.loads(p.read_bytes())["fixture"]) for p in args.protocols]
    if len(roots) < 2:
        parser.error("Supply a stock run and at least one comparison run")
    print(
        json.dumps(
            compare(roots, load_library(args.lz4_library.resolve(strict=True))),
            indent=2,
        )
    )
