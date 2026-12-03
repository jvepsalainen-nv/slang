"""Reorder independent, real GPU renders on one persistent Windows worker at a fixed cache capacity."""

import argparse
from collections import Counter
from contextlib import ExitStack
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from archive_evidence import bundle, digest
from gpu_cache_probe import APIS, BASE, SHADER, Worker
from gpu_cache_probe_report import packets
from replay_trial_review import read, save


API_ID = dict(dx11=1, dx12=2, vk=3, wgpu=7)
CONDITIONS = ("one-four", "ten-four", "ten-fourteen")


def workload(expanded):
    rows = []
    for api in APIS:
        base = [()]
        if expanded and api in ("dx11", "dx12"):
            base += [("-profile", "sm_5_0" if api == "dx11" else "sm_6_0")]
        if expanded and api == "vk":
            base += [("-emit-spirv-via-glsl",)]
        for extra in base:
            for col in (False, True) if expanded else (False,):
                rows.append(dict(api=api, column_major=col, extra=list(extra)))
    return [
        dict(key=i, rep=j, output=f"key-{i:02}-dispatch-{j}.txt", **key)
        for i, key in enumerate(rows)
        for j in range(3)
    ]


def ordered(rows, ordering, reverse):
    if ordering == "grouped":
        return sorted(rows, key=lambda x: (x["key"], x["rep"]), reverse=reverse)
    if ordering == "cyclic":
        return sorted(rows, key=lambda x: (x["rep"], x["key"]), reverse=reverse)
    raise ValueError(ordering)


def render_arm(root, condition, ordering, reverse, name, adapter):
    directory = root / "arms" / name
    expected = (root / "expected.txt").read_text().splitlines()
    plan = read(root / "plan.json")
    port = plan["variants"][condition.split("-")[0]]
    server = Path(port["server"])
    rows = plan["workloads"]["fourteen" if condition.endswith("fourteen") else "four"]
    calls = []
    with ExitStack() as stack:
        worker = Worker(stack, directory / "worker", root / "simple.slang", server)
        start = time.perf_counter()
        for r in ordered(rows, ordering, reverse):
            event = worker.render(
                r["api"],
                True,
                r["column_major"],
                "ordered",
                expected,
                adapter,
                output_name=r["output"],
                extra_args=r["extra"],
            )
            calls.append(dict(key=r["key"], rep=r["rep"], **event))
        elapsed = time.perf_counter() - start
        worker.quit()
        save(
            directory / "renders.json",
            dict(
                pid=worker.process.pid,
                calls=calls,
                orderly_exit=worker.process.returncode,
                render_wall_s=elapsed,
            ),
        )


def audit_arm(directory, condition, ordering, reverse):
    result = read(directory / "renders.json")
    worker = directory / "worker"
    calls = result["calls"]
    declared = ordered(workload(condition.endswith("fourteen")), ordering, reverse)
    if len(calls) != len(declared) or result["orderly_exit"]:
        raise ValueError(f"Incomplete workload at {directory}")
    sent = list(packets(worker / "requests.bin"))
    replies = list(packets(worker / "replies.bin"))
    if sent.pop() != dict(id=len(calls) + 1, method="quit", params={}, jsonrpc="2.0"):
        raise ValueError("Invalid native quit")
    for n, (r, d, msg, response) in enumerate(zip(calls, declared, sent, replies, strict=True), 1):
        if (
            r["ordinal"] != n
            or (r["key"], r["rep"]) != (d["key"], d["rep"])
            or msg
            != dict(
                id=n,
                method="tool",
                params=dict(toolName="render-test", args=r["args"]),
                jsonrpc="2.0",
            )
            or response != dict(id=n, result=r["result"], jsonrpc="2.0")
        ):
            raise ValueError(f"Native packet mismatch at {directory}/{n}")
    traces = list((directory / "cache-trace").glob("*.csv"))
    if len(traces) != 1 or int(traces[0].name.split("-")[0]) != result["pid"]:
        raise ValueError(f"Expected trace of exactly one measured worker at {directory}")
    records, live, counts = iter(calls), {}, Counter()
    max_live = 0
    with traces[0].open(newline="") as stream:
        for stamp, action, api, index, size, status in csv.reader(stream):
            api, index, size, status = map(int, (api, index, size, status))
            counts[action] += 1
            if action in ("create", "hit", "failed"):
                call = next(records)
                if api != API_ID[call["api"]]:
                    raise ValueError(
                        f"Trace identified different API at {directory}/{call['ordinal']}"
                    )
                if action == "create":
                    if status or index in live:
                        raise ValueError("Invalid cache creation")
                    live[index] = call["key"]
                if action == "hit" and live.get(index) != call["key"]:
                    raise ValueError("Different requested descriptors shared a device")
            elif action == "clear":
                live.clear()
            elif action == "evict":
                del live[index]
            else:
                raise ValueError(action)
            if size != len(live):
                raise ValueError(f"Cache size mismatch at {directory}/{stamp}")
            max_live = max(max_live, size)
    if next(records, None) is not None or live or counts["clear"] != 1:
        raise ValueError(f"Incomplete cache event coverage at {directory}")
    job = read(directory / "job.json")
    if (
        job["surviving_descendants"]
        or job["remaining_after_cleanup"]
        or job.get("supervisor_intervention")
        or job["exit_code"]
    ):
        raise ValueError(f"Unclean job at {directory}")
    return dict(
        name=directory.name,
        condition=condition,
        ordering=ordering,
        reverse=reverse,
        calls=len(calls),
        cache_events=dict(counts),
        peak_cached=max_live,
        render_wall_s=result["render_wall_s"],
        job_wall_s=job["parent_wall_s"],
        failed=[r["ordinal"] for r in calls if not r["passed"]],
        adapter_names=sorted({n for r in calls for n in r["adapter"]}),
        remaining=job["remaining_after_cleanup"],
    )


def run(args):
    from host_lock import local_experiment
    from trial_sampler import measure

    root = args.root
    sdk = args.corrected / "fixed/build/Release/bin"
    builds = {"ten": root.parent / "build", "one": root.parent / "active-key/build"}
    while not all((path / "binaries.json").is_file() for path in builds.values()):
        time.sleep(3)
    with local_experiment():
        root.mkdir(parents=True, exist_ok=False)
        variants = {}
        pins = read(args.corrected / "Release/binaries.json")["build"]
        for variant, build in builds.items():
            dest = root / "sdks" / variant / "Release/bin"
            shutil.copytree(sdk, dest)
            module = "render-test-tool.dll"
            shutil.copyfile(build / "obj/Release/bin" / module, dest / module)
            hashes = {
                n: digest(dest / n)
                for n in (
                    module,
                    "test-server.exe",
                    "slang-compiler.dll",
                    "dawn.dll",
                    "dxcompiler.dll",
                    "dxil.dll",
                )
            }
            if hashes[module] != read(build / "binaries.json")[module] or any(
                hashes[n] != pins[n] for n in ("test-server.exe", "slang-compiler.dll")
            ):
                raise ValueError(f"Unpinned binaries at {dest}")
            variants[variant] = dict(server=str(dest / "test-server.exe"), hashes=hashes)
        for path, target in ((SHADER, "simple.slang"), (SHADER + ".expected.txt", "expected.txt")):
            (root / target).write_bytes(
                subprocess.check_output(["git", "-C", str(args.source), "show", f"{BASE}:{path}"])
            )
        arms = [
            (condition, mode, rep == 2, f"{condition}-r{rep}-{mode}")
            for rep in (1, 2)
            for condition in (CONDITIONS if rep == 1 else reversed(CONDITIONS))
            for mode in (("cyclic", "grouped") if rep == 1 else ("grouped", "cyclic"))
        ]
        save(
            root / "plan.json",
            dict(
                variants=variants,
                arms=arms,
                source=BASE,
                shader=SHADER,
                adapter=args.adapter,
                workloads=dict(four=workload(False), fourteen=workload(True)),
                repetitions_per_key=3,
                shader_sha256=digest(root / "simple.slang"),
                probe_sha256=digest(Path(__file__)),
                worker_client_sha256=digest(Path(__file__).with_name("gpu_cache_probe.py")),
            ),
        )
        results, normalized = [], {}
        for condition, ordering, reverse, name in arms:
            directory = root / "arms" / name
            trace = directory / "cache-trace"
            trace.mkdir(parents=True)
            server = Path(variants[condition.split("-")[0]]["server"])
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("SLANG_TEST_SERVER_", "SLANG_CPP_", "SLANG_FAULT_"))
            }
            env["PATH"] = str(server.parent) + os.pathsep + env["PATH"]
            env["SLANG_GPU_CACHE_TRACE_DIR"] = str(trace)
            for k in (
                "SLANG_RECORD_LAYER",
                "SLANG_RECORD_PATH",
                "VK_INSTANCE_LAYERS",
                "SLANG_GPU_ACTIVE_KEY_ONLY",
            ):
                env.pop(k, None)
            if condition.startswith("one-"):
                env["SLANG_GPU_ACTIVE_KEY_ONLY"] = "1"
            cmd = [
                sys.executable,
                "-B",
                str(Path(__file__).resolve()),
                str(root),
                str(args.corrected),
                str(args.source),
                str(args.harness),
                "--adapter",
                args.adapter,
                "--arm",
                name,
            ]
            if measure(
                directory, directory / "job", cmd, samples_enabled=False, deadline_s=300, env=env
            ):
                raise RuntimeError(f"Inspect {directory / 'job.log'}")
            row = audit_arm(directory, condition, ordering, reverse)
            results.append(row)
            case_set = "fourteen" if condition.endswith("fourteen") else "four"
            observed = {
                (r["key"], r["rep"]): (r["args"], r["result"], r["output_words"])
                for r in read(directory / "renders.json")["calls"]
            }
            ref = normalized.setdefault(case_set, observed)
            row["different_requests_or_results"] = [
                list(k) for k, v in observed.items() if ref[k] != v
            ]
            save(root / "results.json", results)
            print(
                name, row["cache_events"], f"{row['render_wall_s']:.3f}s", row["failed"], flush=True
            )
        files = [p for p in (root / "arms").rglob("*") if p.is_file()]
        files.extend(
            root / name for name in ("simple.slang", "expected.txt", "plan.json", "results.json")
        )
        save(root / "archive.json", bundle(root / "gpu-key-order.zip", files, root))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "corrected", "source", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--adapter", default="RTX 4090")
    parser.add_argument("--arm")
    args = parser.parse_args()
    sys.path.append(str(args.harness))
    if args.arm:
        arms = read(args.root / "plan.json")["arms"]
        (arm,) = [r for r in arms if r[-1] == args.arm]
        render_arm(args.root, *arm, args.adapter)
    else:
        run(args)
