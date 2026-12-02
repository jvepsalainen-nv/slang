"""Capture the C++ mixed control's native requests and compare them with the saved Rust run."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def records(path):
    with path.open(encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def relay():
    pid = os.getpid()
    wire = Path(os.environ["SLANG_MIXED_CAPTURE"]) / f"worker-{pid}.jsonl"
    server = os.environ["SLANG_MIXED_SERVER"]
    source = sys.stdin.buffer
    with wire.open("x", encoding="utf-8") as log, subprocess.Popen(
        [server, "-parent-pid", str(pid)], stdin=subprocess.PIPE
    ) as worker:
        try:
            while header := source.readline(1024):
                if not header.lower().startswith(b"content-length:") or source.readline(3) != b"\r\n":
                    raise ValueError(f"Unexpected RPC header {header!r}")
                length = int(header.split(b":", 1)[1])
                if not 0 < length <= 64 * 1024**2:
                    raise ValueError(f"Invalid frame length {length}")
                body = source.read(length)
                if len(body) != length:
                    raise EOFError("Truncated request")
                request = json.loads(body)
                worker.stdin.write(header + b"\r\n" + body)
                worker.stdin.flush()
                log.write(json.dumps(dict(pid=pid, request=request)) + "\n")
            worker.stdin.close()
            return worker.wait(timeout=30)
        except BaseException:
            if worker.poll() is None:
                worker.kill()
            raise


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def control(args):
    from ledger import ledger
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from stage import stage
    from trial_sampler import measure

    cpp = args.matrix / "mixed-8-control-prototype"
    rust = args.matrix / "mixed-8-control-rust"
    frozen = json.loads((cpp / "protocol.json").read_bytes())
    command = list(frozen["command"])
    binary = Path(command[0])
    server = binary.with_name("test-server.exe")
    revision = subprocess.check_output(["git", "-C", str(args.source), "rev-parse", "HEAD"], text=True).strip()
    if revision != frozen["revision"] or digest(binary) != frozen["executable_sha256"]:
        raise ValueError("The fixture revision or C++ executable differs from the scored run")
    native_tools = {name: digest(binary.with_name(name)) for name in ("test-server.exe", "render-test-tool.dll")}
    for arm in (cpp, rust, cpp.parent / "mixed-8-control-stock"):
        runtime = json.loads((arm / "protocol.json").read_bytes())["runtime_binaries"]
        if any(runtime[name] != actual for name, actual in native_tools.items()):
            raise ValueError(f"{arm.name} used different native tools")
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    command[command.index("--cpp-events") + 1] = str(out / "events.jsonl")
    command += ["--cpp-worker", sys.executable, "--cpp-worker-script", str(Path(__file__).resolve())]
    with local_experiment():
        fixture = Path(tempfile.mkdtemp(prefix="slang-mixed-wire-")) / "suite"
        stage(args.source, fixture)
        os.environ.update(SLANG_MIXED_CAPTURE=str(out), SLANG_MIXED_SERVER=str(server),
                          SLANG_TEST_RPC_TIMEOUT_MS=str(frozen["rpc_timeout_ms"]), PYTHONDONTWRITEBYTECODE="1")
        protocol = dict(revision=revision, fixture=str(fixture), command=command, native_server=str(server),
                        coordinator_sha256=digest(binary), native_tools_sha256=native_tools, mask=frozen["mask"])
        (out / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
        measure(fixture, out / "run", command, affinity=int(frozen["mask"], 0), samples_enabled=False)
        ledger(out)

    reconcile(out, cpp, rust)


def reconcile(out, cpp, rust):
    run = json.loads((out / "run.json").read_bytes())
    if run["exit_code"] or run["remaining_after_cleanup"] or run["survivors"]["processes"]:
        raise RuntimeError("The captured control failed or retained a descendant")
    if (out / "cases.jsonl").read_bytes() != (cpp / "cases.jsonl").read_bytes():
        raise ValueError("The capture changed the C++ mixed-control case ledger")

    wire = {}
    for path in out.glob("worker-*.jsonl"):
        for record in records(path):
            msg = record["request"]
            key = record["pid"], msg["id"]
            if key in wire:
                raise ValueError(f"Duplicate wire record {key}")
            wire[key] = msg

    calls = defaultdict(list)
    clean_stops = Counter()
    for event in records(out / "events.jsonl"):
        if event["event"] == "worker_stop":
            if event["exit"] != "0" or not event["exited_before_deadline"] or event["stdout_bytes"]:
                raise ValueError(f"Unclean worker stop {event}")
            clean_stops[event["pid"]] += 1
        if event["event"] == "dispatch":
            msg = wire.pop((event["pid"], event["request"]))
            if msg["method"] != event["method"]:
                raise ValueError("Dispatch method differs from forwarded request")
            calls[event["case"]].append([msg["method"], msg["params"]])
    quits = Counter()
    for (pid, _), msg in wire.items():
        if msg["method"] != "quit" or msg["params"] != {}:
            raise ValueError(f"Unexpected request outside a case dispatch: {msg}")
        quits[pid] += 1
    if not clean_stops or quits != clean_stops or any(n != 1 for n in quits.values()):
        raise ValueError("Shutdown requests and clean worker exits differ")
    saved = defaultdict(list)
    for event in records(rust / "rust-events.jsonl"):
        if event["event"] == "dispatch":
            saved[event["case"]].append([event["method"], event["params"]])
    cases = {e["case"] for e in records(cpp / "cases.jsonl")}
    if len(cases) != 168 or calls.keys() != cases or saved.keys() != cases:
        raise ValueError("The two request streams do not cover the expected mixed cases")
    rows = [dict(case=k, equal=calls[k] == saved[k], cpp=calls[k], rust=saved[k]) for k in sorted(cases)]
    fixtures = {name: Path(json.loads((arm / "protocol.json").read_bytes())["fixture"])
                for name, arm in (("captured", out), ("prototype", cpp), ("rust", rust),
                                  ("stock", cpp.parent / "mixed-8-control-stock"))}
    input_hashes = {}
    for row in rows:
        method, params = row["cpp"][0]
        if len(row["cpp"]) != 1 or len(row["rust"]) != 1 or method != "tool" or params["toolName"] != "render-test":
            raise ValueError(f"Unexpected render workload for {row['case']}")
        args = params["args"]
        if args.count("-o") != 1:
            raise ValueError(f"Expected one render output for {row['case']}")
        rel = Path(args[args.index("-o") + 1])
        if rel.is_absolute() or ".." in rel.parts or rel.parts[:2] != ("tests", "autodiff-dstdlib"):
            raise ValueError(f"Unexpected render output path {rel}")
        source = row["case"].split(" (", 1)[0]
        if (source not in args or Path(source).suffix != ".slang" or ".." in Path(source).parts
                or Path(source).parts[:2] != ("tests", "autodiff-dstdlib")):
            raise ValueError(f"Unexpected shader input {source}")
        if source not in input_hashes:
            input_hashes[source] = {name: digest(root / source) for name, root in fixtures.items()}
        row["source"] = source
        row["output"] = rel.as_posix()
        row["output_sha256"] = {name: digest(root / rel) for name, root in fixtures.items()}
        # An explicit device is already selected before this language option is parsed.
        # Keep the exact requests and identify this particular command-line difference.
        row["cpp_explicit_slang_only"] = False
        if not row["equal"] and args.count("-slang") == 1:
            index = args.index("-slang")
            trimmed = args[:index] + args[index+1:]
            row["cpp_explicit_slang_only"] = (any(dev in args[:index] for dev in ("-cuda", "-llvm"))
                                               and [[method, dict(params, args=trimmed)]] == row["rust"])
    if len({r["output"] for r in rows}) != len(rows):
        raise ValueError("Mixed cases share a render output")
    with (out / "parameters.jsonl").open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    summary = dict(cases=len(rows), equal=sum(r["equal"] for r in rows),
                   cpp_dispatches=sum(map(len,calls.values())), rust_dispatches=sum(map(len,saved.values())),
                   differing_cases=[r["case"] for r in rows if not r["equal"]],
                   captured_case_ledger_sha256=digest(out / "cases.jsonl"),
                   scored_case_ledger_sha256=digest(cpp / "cases.jsonl"),
                   saved_rust_events_sha256=digest(rust / "rust-events.jsonl"),
                   source_hashes=input_hashes,
                   identical_shader_inputs=sum(len(set(v.values())) == 1 for v in input_hashes.values()),
                   cpp_explicit_slang_only=sum(r["cpp_explicit_slang_only"] for r in rows),
                   identical_output_bytes_in_four_runs=sum(len(set(r["output_sha256"].values())) == 1 for r in rows),
                   cpp_shutdown_requests=quits.total(), remaining_after_cleanup=run["remaining_after_cleanup"])
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{summary['equal']} of {len(rows)} cases sent identical methods and parameters")


if __name__ == "__main__":
    if "SLANG_MIXED_CAPTURE" in os.environ:
        raise SystemExit(relay())
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "harness", "matrix", "out"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    control(parser.parse_args())
