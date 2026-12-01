"""Compare stock C++, serial Rust discovery, parallel discovery, and historical file ordering."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from compare import compare
from host_lock import local_experiment
from parallel_study import measure
from runtime_phases import requests
from stage import stage


ORDERS = [
    ("docs", 16, ["readers", "cpp", "mixed", "serial"]),
    ("docs", 8, ["serial", "mixed", "cpp", "readers"]),
    ("default", 8, ["cpp", "readers", "serial", "mixed"]),
    ("default", 16, ["mixed", "serial", "readers", "cpp"]),
]
FOUR_WORKER_ORDERS = [
    ("docs", 4, ["cpp", "serial", "mixed", "readers"]),
    ("default", 4, ["readers", "mixed", "serial", "cpp"]),
]
DOC_FLAGS = ["-test-dir", "docs/generated/tests", "-expected-failure-list",
             "docs/generated/tests/_meta/expected-failures.txt"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp.replace(path)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def summarize(folder, mode, workers):
    stem = folder / mode
    metric = read(stem.with_suffix(".json"))
    samples = read(stem.with_suffix(".activity.json"))
    row = dict(seconds=metric["parent_wall_s"], peak_gib=metric["peak_job_commit_bytes"]/2**30,
               exit_code=metric["exit_code"], processes=metric["processes"],
               half_pool_s=next(r["t_s"] for r in samples if r["worker_cpu_active_interval"] >= workers//2))
    if mode == "cpp":
        return row
    events = folder / (mode+"-events.jsonl")
    manifest = hashlib.sha256()
    with events.open("rb") as stream:
        for line in stream:
            e = json.loads(line)
            if e["event"] == "manifest":
                manifest.update(line)
            elif e["event"] == "startup":
                row["startup"] = e
    row["manifest_sha256"] = manifest.hexdigest()
    spans = requests(folder, mode)
    start = min(a for a, _, _ in spans)
    row["dispatch_s"] = start
    ends = [a for a, _, name in spans if name.startswith("tests/") and name >= "tests/neural/"]
    if ends:
        end = min(ends)
        row["pre_neural_s"] = end-start
        row["pre_neural_outstanding"] = sum(max(0, min(b, end)-max(a, start)) for a,b,_ in spans)/(end-start)
        previous_t = previous_cpu = core_seconds = 0.0
        for sample in samples:
            t, cpu = sample["t_s"], sample["tree_cpu_s"]
            overlap = max(0, min(t, end)-max(previous_t, start))
            if overlap:
                core_seconds += (cpu-previous_cpu)/(t-previous_t)*overlap
            previous_t, previous_cpu = t, cpu
            if t >= end:
                break
        row["pre_neural_mean_cores"] = core_seconds/(end-start)
    return row


def run(root, source, native_bin, serial, parallel, four_workers=False):
    out = root/"startup-scheduling"
    original = read(root/"matched-docs/protocol.json")
    revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if revision != original["fixture_revision"]:
        raise ValueError(f"Different fixture revision {revision}")
    frozen = {Path(p).name: v for p,v in original["hashes"].items()}
    for name in ("slang-test.exe", "slangc.exe", "test-server.exe"):
        if digest(native_bin/name) != frozen[name]:
            raise ValueError(f"Different reference executable {name}")
    binaries = {"cpp": native_bin/"slang-test.exe", "serial":serial, "readers":parallel, "mixed":parallel}
    orders = FOUR_WORKER_ORDERS if four_workers else ORDERS
    protocol = dict(orders=orders, source=revision, docs_flags=DOC_FLAGS,
                    binaries={mode:digest(path) for mode,path in binaries.items()},
                    schedules={s:digest(out/(s+"-order.json")) for s in ("docs","default")})
    protocol_path = out/("four-worker-protocol.json" if four_workers else "protocol.json")
    if protocol_path.exists() and read(protocol_path) != json.loads(json.dumps(protocol)):
        raise ValueError("Existing experiment has a different protocol")
    write(protocol_path, protocol)
    for suite, workers, modes in orders:
        folder = out/f"{suite}-{workers}"
        folder.mkdir(exist_ok=True)
        with local_experiment():
            for mode in modes:
                stem = folder/mode
                events = folder/(mode+"-events.jsonl") if mode != "cpp" else None
                cmd = [str(binaries[mode]), "-use-test-server", "-server-count", str(workers)]
                if suite == "docs":
                    cmd += DOC_FLAGS
                if events:
                    cmd += ["--bin-dir", str(native_bin), "--events", str(events)]
                if mode == "mixed":
                    cmd += ["--schedule-order", str(out/(suite+"-order.json"))]
                if stem.with_suffix(".json").exists():
                    if read(stem.with_suffix(".json"))["command"] != cmd:
                        raise ValueError(f"Existing run has different arguments {stem}")
                    if events and not stem.with_suffix(".offsets.json").exists():
                        raise ValueError(f"Missing event timestamps {stem}")
                    continue
                # The longest generated source name and its native outputs must fit Win32 paths.
                # Keep the fixtures independent and the evidence under its descriptive directory.
                name = f"{suite[0:2]}-{workers}-{mode[0]}"
                fixture = root/"fx"/name
                attempt = 1
                while fixture.exists():
                    attempt += 1
                    fixture = root/"fx"/f"{name}-{attempt}"
                print(f"Staging {suite} {workers} {mode}", flush=True)
                stage(source, fixture)
                (folder/(mode+"-fixture.txt")).write_text(str(fixture), encoding="utf-8")
                metric, _ = measure(fixture, stem, cmd, events)
                print(f"{suite} {workers} {mode} {metric['parent_wall_s']:.2f} s", flush=True)
            rows = {mode:summarize(folder, mode, workers) for mode in modes}
            for mode in modes:
                if mode != "cpp":
                    parity = compare(folder/"cpp.log", folder/(mode+"-events.jsonl"), folder/("parity-"+mode))
                    rows[mode]["issues"] = parity["issues"]
                    rows[mode]["native_ids"] = parity["native_final_ids"]
                    rows[mode]["rust_ids"] = parity["rust_final_ids"]
            write(folder/"results.json", rows)
            if len({r["manifest_sha256"] for r in rows.values() if "manifest_sha256" in r}) != 1:
                raise ValueError(f"Rust manifest changed in {folder}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "source", "native_bin", "serial", "parallel"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--four-workers",action="store_true",help="Run the four-slot comparison for both suites.")
    args=parser.parse_args()
    run(args.root.resolve(),args.source.resolve(),args.native_bin.resolve(),args.serial.resolve(),
        args.parallel.resolve(),args.four_workers)
