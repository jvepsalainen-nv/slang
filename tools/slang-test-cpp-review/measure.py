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

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "harness", "bin", "out"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2, 4, 8, 16), default=8)
    parser.add_argument("--device-permits", type=int, help="Override the prototype's native device-group ceiling")
    parser.add_argument("--physical-cores", type=int, choices=(1, 2, 4, 8, 16), default=8)
    parser.add_argument("--suite", choices=("default", "generated", "mixed", "compiler"), default="default")
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--scratch", type=Path, default=Path(tempfile.gettempdir()))
    parser.add_argument("--order", choices=("compatible", "resources", "history"), default="compatible")
    parser.add_argument("--history", type=lambda p: Path(p).resolve())
    parser.add_argument("--cold", action="store_true")
    parser.add_argument("--no-samples", action="store_true")
    parser.add_argument("--no-events", action="store_true")
    parser.add_argument("--rust", action="store_true")
    parser.add_argument("--compiler-files", type=lambda p: Path(p).resolve())
    args = parser.parse_args(argv)
    if args.device_permits is not None and (not args.runner or args.rust or not 1 <= args.device_permits <= args.workers):
        parser.error("--device-permits requires a C++ prototype and a limit between one and --workers")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from trial_sampler import measure
    from stage import stage

    rev = subprocess.check_output(["git", "-C", str(args.source), "rev-parse", "HEAD"], text=True).strip()
    if rev != BASE:
        raise ValueError(f"Fixture revision {rev} differs from {BASE}")
    runner = (args.runner or args.bin / "slang-test.exe").resolve()
    topology, cpus = performance_cores(min(args.physical_cores, 8))
    if args.physical_cores == 16:
        chosen = {}
        for cpu in sorted((c for c in topology if c["group"]==0),key=lambda c:(-c["efficiency"],c["logical"])):
            chosen.setdefault(cpu["core"],cpu["logical"])
        cpus = list(chosen.values())[:args.physical_cores]
    if len(cpus) != args.physical_cores:
        raise ValueError(f"Unable to allocate {args.physical_cores} distinct physical cores")
    deadline_s = 7200 if args.physical_cores==1 or args.workers==1 else 2400
    mask = sum(1 << cpu for cpu in cpus)
    cli = [str(runner), "-use-test-server", "-server-count", str(args.workers)]
    if args.suite == "generated":
        cli += ["-test-dir", "docs/generated/tests", "-expected-failure-list",
                "docs/generated/tests/_meta/expected-failures.txt"]
    elif args.suite == "compiler":
        if not args.compiler_files:
            raise ValueError("The compiler control requires the frozen --compiler-files selection")
        cli += ["-include-list", str(args.compiler_files), "-disable-retries"]
    elif args.suite == "mixed":
        cli += ["tests/autodiff-dstdlib/"]
    if args.rust:
        if digest(runner) != "c58a9d1582faf320cdce8d8a7b969c38e63fcf2a5929b73c287ae455f22f0f88":
            raise ValueError("Unexpected frozen Rust executable")
        cli += ["--bin-dir", str(args.bin), "--events", str(args.out / "rust-events.jsonl")]
    elif args.runner:
        cli += ["--cpp-schedule", args.order]
        if args.device_permits is not None:
            cli += ["--cpp-device-permits", str(args.device_permits)]
        if args.order == "history":
            if not args.history:
                raise ValueError("History scheduling needs --history with measured costs")
            cli += ["--cpp-history", str(args.history)]
        if not args.no_events:
            cli += ["--cpp-events", str(args.out / "events.jsonl")]
    args.out.mkdir(parents=True, exist_ok=False)
    with local_experiment():
        tools = {p.name: digest(p) for p in args.bin.iterdir() if p.suffix.lower() in (".exe", ".dll")}
        if tools["slang-test.exe"] != "dfd2c582ec5cebd9d65ae15d7cffc1533790879182e4cf9c2c993fc7f7b62dcf":
            raise ValueError("Unexpected stock Release coordinator")
        scratch = Path(tempfile.mkdtemp(prefix="cpp-trial-", dir=args.scratch)).resolve() / "suite"
        stage(args.source, scratch)
        for name in tuple(os.environ):
            if name.startswith("SLANG_CPP_") or name.startswith("SLANG_FAULT_"):
                del os.environ[name]
        cache_policy = "fresh fixture and processes, shared warm OS and driver caches"
        if args.cold:
            cache_policy = "fresh empty private temp, CUDA, GL and XDG caches; OS cache uncontrolled"
            for rel, names in (("temp", ["TEMP", "TMP", "TMPDIR"]), ("cuda", ["CUDA_CACHE_PATH"]),
                               ("gl", ["__GL_SHADER_DISK_CACHE_PATH"]), ("xdg", ["XDG_CACHE_HOME"])):
                private = scratch.parent / "cache" / rel
                private.mkdir(parents=True, exist_ok=False)
                for name in names:
                    os.environ[name] = str(private)
        os.environ["SLANG_TEST_RPC_TIMEOUT_MS"] = "120000"
        protocol = dict(revision=rev, fixture=str(scratch), suite=args.suite, command=cli,
                        executable_sha256=digest(runner), runtime_binaries=tools,
                        harness_sha256={k: digest(args.harness / (k + ".py")) for k in HARNESSES},
                        host=platform.node(), topology=topology, selected_logical=cpus, mask=hex(mask),
                        physical_cores=args.physical_cores, supervisor_deadline_s=deadline_s,
                        worker_ceiling=args.workers, gpu_ceiling=args.device_permits or args.workers, retries="disabled" if args.suite=="compiler" else "native Release defaults",
                        cache=cache_policy, schedule=args.order if args.runner and not args.rust else "native",
                        history_sha256=digest(args.history) if args.history else None,
                        sampler_sha256=digest(Path(__file__).with_name("trial_sampler.py")),
                        samples_enabled=not args.no_samples,
                        rpc_timeout_ms=120000, default_median_target=0.90,
                        generated_median_ceiling=1.05, peak_tree_ceiling=1.10,
                        supervisor_start_utc=datetime.now(timezone.utc).isoformat())
        (args.out / "protocol.json").write_text(json.dumps(protocol, indent=2))
        measure(scratch, args.out / "run", cli, affinity=mask, samples_enabled=not args.no_samples, deadline_s=deadline_s)

def run_arm(arguments, environment=None):
    """Run on the mutex-owning thread and restore the caller's environment for the next arm."""
    previous_env = os.environ.copy()
    previous_path = sys.path[:]
    previous_bytecode = sys.dont_write_bytecode
    try:
        if environment:
            os.environ.update(environment)
        main(arguments)
    finally:
        for name in os.environ.keys() - previous_env.keys():
            del os.environ[name]
        for name, value in previous_env.items():
            if os.environ.get(name) != value:
                os.environ[name] = value
        sys.path[:] = previous_path
        sys.dont_write_bytecode = previous_bytecode


if __name__ == "__main__":
    main()
