"""Verify trial input identities, physical affinity and non-overlapping measured process trees."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def read(path):
    return json.loads(path.read_bytes())


def executable_products(repo):
    # runExecutableTest puts each compiled program next to the coordinator.
    # Derive the paths from the measured revision independently of hash changes.
    output = subprocess.check_output(["git","-C",str(repo),"grep","-l","-z","-E",
        "^[[:space:]]*//[[:space:]]*TEST([^:]*)?:EXECUTABLE:", "783706505","--",
        "tests","docs/generated/tests"])
    products = {}
    for entry in output.decode().strip("\0").split("\0"):
        source = entry.split(":",1)[1]
        products.setdefault(Path(source).stem+".exe",[]).append(source)
    return products


def planned(matrix, physical, server):
    m = read(matrix/"matrix.json")
    p = read(physical/"experiment.json")
    s = read(server/"experiment.json")
    native = s["build"]["original_sha256"]
    for arm in m["arms"]:
        runner = arm["name"]
        binary = m["candidate" if runner == "prototype" else runner]
        yield "matrix", matrix/arm["key"], arm["suite"], arm["slots"], 8, binary, native, arm
    for suite, cores in p["schedule"]:
        for runner, digest in (("stock", p["stock"]), ("prototype", p["candidate"])):
            yield "physical", physical/f"{suite}-{cores}-{runner}", suite, cores, cores, digest, native, {"name": runner}
    for arm in s["arms"]:
        field = "stock_sha256" if arm["runner"] == "stock" else "candidate_sha256"
        yield ("native-server", server/arm["key"], arm["suite"], s["workers"], 8,
               s["build"][field], s["build"]["profile_sha256"], {"name": arm["runner"]})


def command_checks(protocol, suite, slots, options):
    command = protocol["command"]
    expected = ["-use-test-server", "-server-count", str(slots)]
    # Input paths can differ across reproductions. Rehash their contents on the measurement host.
    inputs = {"-include-list": "<selection>", "--cpp-history": "<history>", "--bin-dir": "<SDK>"}
    outputs = {"--events": "rust-events.jsonl", "--cpp-events": "events.jsonl"}
    actual = command[1:].copy()
    for i, flag in enumerate(command[1:-1]):
        if flag in outputs:
            actual[i+1] = Path(command[i+2].replace("\\", "/")).name
        if flag in inputs and command[i+2]:
            actual[i+1] = inputs[flag]
    if suite == "generated":
        expected += ["-test-dir", "docs/generated/tests", "-expected-failure-list",
                     "docs/generated/tests/_meta/expected-failures.txt"]
    elif suite == "compiler":
        expected += ["-include-list", inputs["-include-list"], "-disable-retries"]
    elif suite == "mixed":
        expected += ["tests/autodiff-dstdlib/"]
    policy = "native"
    if options["name"] == "prototype":
        policy = options.get("policy", "history" if suite in ("default","generated") else "resources")
        expected += ["--cpp-schedule", policy]
        if policy == "history":
            expected += ["--cpp-history", inputs["--cpp-history"]]
        if options.get("events", True):
            expected += ["--cpp-events", outputs["--cpp-events"]]
    elif options["name"] == "rust":
        expected += ["--bin-dir", inputs["--bin-dir"], "--events", outputs["--events"]]
    return {
        "complete suite command and flags": actual == expected,
        "scheduled policy": protocol["schedule"] == policy,
        "instrumentation setting": protocol["samples_enabled"] == options.get("samples", True),
        "cache protocol": protocol["cache"] == (
            "fresh empty private temp, CUDA, GL and XDG caches; OS cache uncontrolled" if options.get("cold")
            else "fresh fixture and processes, shared warm OS and driver caches"),
        "native RPC timeout": protocol["rpc_timeout_ms"] == 120000,
    }


def verify(matrix, physical, server, allow_partial, rehash=False):
    rows, missing, errors = [], [], []
    fixtures, hosts, masks = set(), set(), {}
    native_tools, inspected, contents = {}, {}, {}
    checked_data = {}
    products = executable_products(Path(__file__).resolve().parents[2])
    manifest = read(matrix/"matrix.json")
    for study, directory, suite, slots, cores, binary, native, options in planned(matrix,physical,server):
        arm = study+"/"+directory.name
        if not (directory/"run.json").is_file():
            missing.append(arm)
            continue
        protocol = read(directory/"protocol.json")
        run = read(directory/"run.json")
        cpus = protocol["selected_logical"]
        selected = [r for r in protocol["topology"] if r["logical"] in cpus and r["group"] == 0]
        physical_ids = {(r["group"],r["core"]) for r in protocol["topology"]
                        if r["logical"] in cpus and r["group"] == 0}
        mask = sum(1 << cpu for cpu in cpus)
        hosts.add(protocol["host"])
        command = protocol["command"]
        runtime = Path(command[command.index("--bin-dir")+1]) if "--bin-dir" in command else Path(command[0]).parent
        binaries = protocol["runtime_binaries"]
        checks = {
            **command_checks(protocol, suite, slots, options),
            "fixture revision": protocol["revision"] == "783706505ad5635cde24d2f59e6f393bc52d4e95",
            "fresh fixture": protocol["fixture"] not in fixtures,
            "suite": protocol["suite"] == suite,
            "identical command": protocol["command"] == run["command"],
            "coordinator binary": protocol["executable_sha256"] == binary,
            "native server binary": protocol["runtime_binaries"]["test-server.exe"] == native,
            "worker and device caps": protocol["worker_ceiling"] == slots == protocol["gpu_ceiling"],
            "physical cores": len(cpus) == cores == len(physical_ids),
            "performance cores at primary allocation": cores != 8 or all(
                r["efficiency"] == max(t["efficiency"] for t in protocol["topology"]) for r in selected),
            "job and parent affinity": hex(mask) == protocol["mask"] == run["job_affinity_mask"]
                                        == run["coordinator_affinity_mask"],
            "equal affinity at equal core count": masks.setdefault(cores,mask) == mask,
            "retry policy": protocol["retries"] == ("disabled" if suite=="compiler" else "native Release defaults"),
            "cleanup": run["remaining_after_cleanup"] == 0 and run["verified_tree_empty_s"] is not None,
            "completed": not run.get("supervisor_intervention"),
        }
        history = protocol.get("history_sha256")
        if study in ("matrix", "physical"):
            checks["frozen cost history"] = history == (
                manifest["histories"][suite] if protocol["schedule"] == "history" and suite in manifest["histories"] else None)
        fixtures.add(protocol["fixture"])
        errors.extend(arm+" / "+name for name,ok in checks.items() if not ok)
        for name, expected in binaries.items():
            if name not in products and name not in ("test-server.exe", "slang-test-cpp.exe"):
                if native_tools.setdefault(name,expected) != expected:
                    errors.append(arm+" / different native tool "+name)
        if rehash:
            inputs = [(runtime/name,d) for name,d in binaries.items() if name not in products]
            data = []
            if suite == "compiler" and "-include-list" in command:
                data.append((Path(command[command.index("-include-list")+1]), manifest["compiler_files"]))
            if history and "--cpp-history" in command:
                data.append((Path(command[command.index("--cpp-history")+1]), history))
            for path, expected in data:
                if path not in checked_data:
                    with path.open("rb") as stream:
                        checked_data[path] = hashlib.file_digest(stream, "sha256").hexdigest()
                if checked_data[path] != expected:
                    errors.append(arm+" / workload input SHA-256 "+str(path))
            for path, expected in [(Path(command[0]),binary), *inputs]:
                if path not in inspected:
                    info = path.stat()
                    identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
                    if identity not in contents:
                        with path.open("rb") as stream:
                            contents[identity] = hashlib.file_digest(stream, "sha256").hexdigest()
                    inspected[path] = contents[identity]
                if inspected[path] != expected:
                    errors.append(arm+" / local SHA-256 "+str(path))
        launch = run["launch_utc_ns"]
        empty = run["verified_tree_empty_s"]
        rows.append(dict(arm=arm, study=study, host=protocol["host"], mask=hex(mask),
                         staged_directory_test_product_hashes={n:binaries[n] for n in products if n in binaries},
                         slots=slots, physical_cores=cores, launch_utc_ns=launch,
                         empty_utc_ns=launch+round(empty*1e9) if empty is not None else None))
    if len(hosts) > 1:
        errors.append("measurement host changed")
    rows.sort(key=lambda r:r["launch_utc_ns"])
    gaps = []
    latest = None
    for r in rows:
        if latest:
            gap = (r["launch_utc_ns"]-latest["empty_utc_ns"])/1e9
            gaps.append(gap)
            if gap < 0:
                errors.append(f"{latest['arm']} overlaps {r['arm']} by {-gap:.3f} seconds")
        if r["empty_utc_ns"] is not None and (not latest or r["empty_utc_ns"] > latest["empty_utc_ns"]):
            latest = r
    if missing and not allow_partial:
        errors.append(f"{len(missing)} planned runs missing")
    return dict(counts=dict(Counter(r["study"] for r in rows)), missing=missing, errors=errors,
                shared_tool_sha256=native_tools,
                test_program_producers=products,
                workload_input_sha256={str(path): digest for path, digest in checked_data.items()},
                local_binary_paths_checked=len(inspected), distinct_binary_files_hashed=len(contents),
                min_gap_s=min(gaps,default=None), intervals=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix","physical","server","output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--rehash-harness",type=Path,
                        help="Rehash local SDK layouts under the shared workstation measurement lock")
    a = parser.parse_args()
    if a.rehash_harness:
        sys.path.append(str(a.rehash_harness.resolve()))
        from host_lock import local_experiment
        with local_experiment():
            report = verify(a.matrix,a.physical,a.server,a.allow_partial,True)
    else:
        report = verify(a.matrix,a.physical,a.server,a.allow_partial)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2))
    print(report["counts"], len(report["missing"]), "missing", report["errors"])
    raise SystemExit(int(bool(report["errors"])))
