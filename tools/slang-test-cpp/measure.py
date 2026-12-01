"""Run one frozen Windows trial arm in a fresh fixture with the shared workstation lock."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

BASE = "783706505ad5635cde24d2f59e6f393bc52d4e95"
HARNESSES = ("host_lock", "stage", "four_core_trial", "measure_windows",
             "windows_activity", "windows_telemetry")

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "harness", "bin", "out"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    parser.add_argument("--workers", type=int, choices=(4, 8, 16), default=8)
    parser.add_argument("--suite", choices=("default", "generated", "mixed", "compiler"), default="default")
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--scratch", type=Path, default=Path(tempfile.gettempdir()))
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from measure_windows import measure
    from stage import stage

    rev = subprocess.check_output(["git", "-C", str(args.source), "rev-parse", "HEAD"], text=True).strip()
    if rev != BASE:
        raise ValueError(f"Fixture revision {rev} differs from {BASE}")
    runner = (args.runner or args.bin / "slang-test.exe").resolve()
    tools = {p.name: digest(p) for p in args.bin.iterdir() if p.suffix.lower() in (".exe", ".dll")}
    if tools["slang-test.exe"] != "dfd2c582ec5cebd9d65ae15d7cffc1533790879182e4cf9c2c993fc7f7b62dcf":
        raise ValueError("Unexpected stock Release coordinator")
    topology, cpus = performance_cores(8)
    mask = sum(1 << cpu for cpu in cpus)
    cli = [str(runner), "-use-test-server", "-server-count", str(args.workers)]
    if args.suite == "generated":
        cli += ["-test-dir", "docs/generated/tests", "-expected-failure-list",
                "docs/generated/tests/_meta/expected-failures.txt"]
    elif args.suite == "compiler":
        cli += ["tests/initializer-list", "-api", "cpu+llvm"]
    elif args.suite == "mixed":
        cli += ["tests/autodiff-dstdlib/"]
    args.out.mkdir(parents=True, exist_ok=False)
    with local_experiment():
        scratch = Path(tempfile.mkdtemp(prefix="cpp-trial-", dir=args.scratch)).resolve() / "suite"
        stage(args.source, scratch)
        os.environ["SLANG_TEST_RPC_TIMEOUT_MS"] = "120000"
        protocol = dict(revision=rev, fixture=str(scratch), suite=args.suite, command=cli,
                        executable_sha256=digest(runner), runtime_binaries=tools,
                        harness_sha256={k: digest(args.harness / (k + ".py")) for k in HARNESSES},
                        host=platform.node(), topology=topology, selected_logical=cpus, mask=hex(mask),
                        worker_ceiling=args.workers, gpu_ceiling=args.workers, retries="native Release defaults",
                        cache="fresh fixture and processes, shared warm OS and driver caches",
                        rpc_timeout_ms=120000, default_median_target=0.90,
                        generated_median_ceiling=1.05, peak_tree_ceiling=1.10,
                        supervisor_start_utc=datetime.now(timezone.utc).isoformat())
        (args.out / "protocol.json").write_text(json.dumps(protocol, indent=2))
        if args.runner:
            os.environ["SLANG_CPP_EVENTS"] = str(args.out / "events.jsonl")
        measure(scratch, args.out / "run", cli, affinity=mask)

if __name__ == "__main__":
    main()
