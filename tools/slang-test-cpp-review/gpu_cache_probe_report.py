"""Verify the paired GPU cache experiment and assemble a portable evidence bundle."""

import argparse
import json
from pathlib import Path
import re
from statistics import median
import sys

from archive_evidence import bundle, digest
from gpu_cache_probe import APIS, ORDER
from replay_trial_review import read, save


def packets(file):
    with file.open("rb") as stream:
        while header := stream.readline(4096):
            size = re.fullmatch(rb"Content-Length:\s*(\d+)\r\n", header, re.I)
            if not size or stream.readline(4096) != b"\r\n" or not 0 < int(size[1]) <= 16 * 1024**2:
                raise ValueError(f"Invalid frame in {file}")
            body = stream.read(int(size[1]))
            if len(body) != int(size[1]):
                raise EOFError(f"Incomplete frame in {file}")
            yield json.loads(body)


def snapshot(observation, phase):
    sample = observation["measurements"][phase]
    gpu = [
        d["vram_used_bytes"]
        for s in sample["nvml"]
        for d in s["nvidia"]
        if d["index"] == 0 and "vram_used_bytes" in d
    ]
    pid = observation["pids"]["A"]
    rows = [r for r in sample["wddm_by_process"] if r["Name"].startswith(f"pid_{pid}_")]
    return dict(
        board_mib=median(gpu) / 2**20 if gpu else None,
        a_dedicated_mib=sum(int(r["DedicatedUsage"]) for r in rows) / 2**20 if rows else None,
        a_committed_mib=sum(int(r["TotalCommitted"]) for r in rows) / 2**20 if rows else None,
        wddm_error=sample["wddm_error"],
        a_wddm_instances=len(rows),
    )


def analyze(root):
    summaries = read(root / "summary.json")
    protocol = read(root / "protocol.json")
    assert protocol["order"] == list(ORDER)
    if len(summaries) != len(ORDER):
        raise ValueError(f"{len(summaries)} of {len(ORDER)} rounds available")
    measured = []
    for i, cache in enumerate(ORDER, 1):
        name = f"round-{i}-{cache}"
        directory = root / name
        job = read(directory / "job.json")
        obs = read(directory / "observations.json")
        if summaries[i - 1]["round"] != name or summaries[i - 1]["job"] != job:
            raise ValueError("Measured job differs from the round summary")
        if job["exit_code"] or job["remaining_after_cleanup"] or job["surviving_descendants"]:
            raise ValueError(f"Unclean worker job at {name}")
        if len(set(obs["pids"].values())) != 2 or obs["orderly_exits"] != {"A": 0, "B": 0}:
            raise ValueError(f"Unclean process exits at {name}")
        for role in ("A", "B"):
            sent = list(packets(directory / role / "requests.bin"))
            received = list(packets(directory / role / "replies.bin"))
            calls = [r for r in obs["renders"] if r["role"] == role]
            if sent.pop() != dict(id=len(calls) + 1, method="quit", params={}, jsonrpc="2.0"):
                raise ValueError(f"Invalid native quit at {name}/{role}")
            for n, (msg, reply, call) in enumerate(zip(sent, received, calls, strict=True), 1):
                if msg != dict(
                    id=n,
                    method="tool",
                    params=dict(toolName="render-test", args=call["args"]),
                    jsonrpc="2.0",
                ) or reply != dict(id=n, result=call["result"], jsonrpc="2.0"):
                    raise ValueError(f"Native packet mismatch at {name}/{role}/{n}")
        sequence = [
            (role, phase, api, column_major)
            for role, phase, column_major in (
                ("B", "baseline", False),
                ("A", "prime", False),
                ("A", "prime", True),
                ("B", "A-alive", False),
                ("B", "after-release", False),
            )
            for api in APIS
        ]
        failures = []
        for r, (role, phase, api, column_major) in zip(obs["renders"], sequence, strict=True):
            args = r["args"]
            declared = [v for v in args if v in {"-" + name for name in APIS}]
            if (
                (r["role"], r["phase"], r["api"], r["column_major"])
                != (role, phase, api, column_major)
                or r["pid"] != obs["pids"][role]
                or ("-cache-rhi-device" in args) != (role == "A" and cache == "on")
                or ("-matrix-layout-column-major" in args) != column_major
                or declared != ["-" + api]
                or "-compile-only" in args
                or "-only-startup" in args
            ):
                raise ValueError(f"Unexpected request, {name}, {r}")
            filename = args[args.index("-o") + 1]
            if filename != f"result-{r['ordinal']}.txt":
                raise ValueError(f"Unexpected shader output path {filename}")
            output = directory / role / filename
            words = output.read_text().splitlines() if output.exists() else []
            adapters = re.findall(
                r"^Using graphics adapter: ([^\r\n]+)", r["result"]["stdOut"], re.M
            )
            passed = (
                r["result"]["result"] == r["result"]["returnCode"] == 0
                and len(adapters) == 1
                and protocol["adapter"].casefold() in adapters[0].casefold()
                and words == protocol["expected"]
            )
            if (r["passed"], r["adapter"], r["output_words"]) != (passed, adapters, words):
                raise ValueError(f"Observed dispatch differs from stored output at {output}")
            if not passed:
                failures.append(
                    dict(
                        role=role,
                        phase=phase,
                        api=api,
                        ordinal=r["ordinal"],
                        result=r["result"],
                        output_words=r["output_words"],
                    )
                )
        stderr = "\n".join(
            (directory / role / "worker.stderr").read_text(errors="replace") for role in ("A", "B")
        )
        raw_reports = (
            stderr
            + "\n"
            + "\n".join(
                r["result"]["stdError"] + "\n" + r["result"]["debugLayer"] for r in obs["renders"]
            )
        )
        signatures = {
            pattern: len(re.findall(pattern, raw_reports, re.I))
            for pattern in (
                "D3D12CreateDevice failed",
                "E_OUTOFMEMORY|0x8007000e",
                "Unable to create renderer",
            )
        }
        measured.append(
            dict(
                round=name,
                failures=failures,
                signatures=signatures,
                adapter_names=sorted({n for r in obs["renders"] for n in r["adapter"]}),
                driver=obs.get("driver"),
                snapshots={
                    phase: snapshot(obs, phase)
                    for phase in ("baseline", "A-idle", "B-probed", "A-exited")
                },
            )
        )
    save(root / "comparison.json", measured)
    files = [
        p
        for p in root.rglob("*")
        if p.is_file() and p.suffix != ".zip" and p.name != "archive.json"
    ]
    record = bundle(root / "gpu-cache-probe.zip", files, root)
    if record["sha256"] != digest(root / record["bundle"]):
        raise ValueError("Invalid bundle digest")
    save(root / "archive.json", record)
    print(record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("harness", type=Path)
    args = parser.parse_args()
    sys.path.append(str(args.harness.resolve()))
    from host_lock import local_experiment

    with local_experiment():
        analyze(args.root.resolve())
