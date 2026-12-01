"""Compare the stock and frozen Rust runners at four workers with and without CPU affinity."""
import ctypes
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

from compare import compare
from host_lock import local_experiment
from parallel_study import measure
from stage import stage


def performance_cores(count):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    needed = ctypes.c_uint32()
    kernel.GetSystemCpuSetInformation(None, 0, ctypes.byref(needed), None, 0)
    buf = ctypes.create_string_buffer(needed.value)
    if not kernel.GetSystemCpuSetInformation(buf, len(buf), ctypes.byref(needed), None, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    topology = []
    offset = 0
    while offset < needed.value:
        size, kind = struct.unpack_from("<II", buf, offset)
        if size < 8 or offset + size > needed.value:
            raise ValueError("Invalid system CPU set information")
        if kind == 0:
            group, logical, core, _, _, efficiency = struct.unpack_from("<H5B", buf, offset + 12)
            topology.append(dict(group=group, logical=logical, core=core, efficiency=efficiency))
        offset += size
    selected = {}
    group_zero = [cpu for cpu in topology if cpu["group"] == 0]
    best = max(cpu["efficiency"] for cpu in group_zero)
    for cpu in sorted(group_zero, key=lambda row: row["logical"]):
        if cpu["efficiency"] == best:
            selected.setdefault(cpu["core"], cpu["logical"])
    if len(selected) < count:
        raise ValueError("Too few distinct high-performance cores in processor group zero")
    return topology, list(selected.values())[:count]


def run(root, source, native_bin, repeat_pinned=False):
    out = root / "four-workers"
    out.mkdir(exist_ok=True)
    topology, cpus = performance_cores(4)
    mask = sum(1 << cpu for cpu in cpus)
    reference = json.loads((root / "ellie-full/protocol.json").read_text())
    rust = root / "slang-test-rs-99cc0732a.exe"
    binaries = [rust, native_bin / "slang-test.exe", native_bin / "test-server.exe"]
    hashes = {}
    for binary in binaries:
        with binary.open("rb") as stream:
            hashes[str(binary)] = hashlib.file_digest(stream, "sha256").hexdigest()
        if hashes[str(binary)] != reference["binary_hashes"][str(binary)]:
            raise ValueError(f"Different binary from the 8/16-worker profiles: {binary}")
    runs = [("pinned", "A"), ("pinned", "B"), ("unrestricted", "B"), ("unrestricted", "A")]
    revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    protocol = dict(runs=runs, workers=4, cpu_sets=topology, selected_logical_cpus=cpus,
                    pinned_job_mask=hex(mask), fixture_revision=revision, binary_sha256=hashes,
                    corpus="full Windows default including both unit modules", retries=False,
                    cache="warm OS caches, fresh fixture and workers per invocation")
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2))
    with local_experiment():
        if repeat_pinned:
            directory = out/"pinned-repeat"
            directory.mkdir(exist_ok=True)
            fixture = directory/"fixtures-A4"
            stage(source, fixture)
            args = ["-use-test-server", "-server-count", "4", "-disable-retries"]
            measure(fixture, directory/"A4", [str(binaries[1]), *args], affinity=mask)
            compare(directory/"A4.log", out/"pinned/B4-events.jsonl", directory/"parity")
            from four_core_report import render
            render(root)
            return
        for condition, arm in runs:
            directory = out / condition
            directory.mkdir(exist_ok=True)
            key = arm + "4"
            stem = directory / key
            if not stem.with_suffix(".json").exists():
                fixture = directory / ("fixtures-" + key)
                stage(source, fixture)
                args = ["-use-test-server", "-server-count", "4", "-disable-retries"]
                events = directory / "B4-events.jsonl"
                cmd = [str(binaries[1]), *args] if arm == "A" else [
                    str(rust), *args, "--bin-dir", str(native_bin), "--events", str(events)]
                measure(fixture, stem, cmd, events if arm == "B" else None,
                        affinity=mask if condition == "pinned" else None)
            if all((directory / (name + "4.json")).is_file() for name in "AB"):
                compare(directory / "A4.log", directory / "B4-events.jsonl", directory / "parity")
                from four_core_report import render
                render(root)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    for arg in ("root", "source", "native_bin"):
        parser.add_argument(arg, type=lambda s: Path(s).resolve())
    parser.add_argument("--repeat-pinned-baseline", action="store_true")
    args = parser.parse_args()
    run(args.root, args.source, args.native_bin, args.repeat_pinned_baseline)
