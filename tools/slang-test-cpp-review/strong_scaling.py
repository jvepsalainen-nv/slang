"""Compute strong scaling against one server on one physical core with workload checks."""
import argparse
from collections import defaultdict
import json
from pathlib import Path


def native_method_sequences(path):
    methods = defaultdict(list)
    with (path/"events.jsonl").open(encoding="utf-8") as stream:
        for r in map(json.loads,stream):
            if r["event"] == "dispatch":
                methods[r["case"]].append((r["method"],r["attempt"],r["replay"]))
    return methods


def load_run(path):
    def read(name):
        return json.loads((path/name).read_bytes())
    run, protocol = read("run.json"), read("protocol.json")
    cores = protocol["physical_cores"]
    if protocol["worker_ceiling"] != cores or protocol["gpu_ceiling"] != cores:
        raise ValueError(f"{path} is not a matched-core arm")
    with (path/"cases.jsonl").open(encoding="utf-8") as stream:
        cases = {r["case"]: r for r in map(json.loads,stream)}
    methods = native_method_sequences(path)
    cpu = run["tree_kernel_cpu_s"] + run["tree_user_cpu_s"]
    return protocol, cases, methods, run["parent_wall_s"], cpu


def compare(matched, fixed):
    rows = []
    for suite in ("default","generated"):
        def directory(n):
            return (fixed if n == 8 else matched)/"arms"/f"{suite}-{n}-r1-prototype"
        ref, signals, calls, serial, serial_cpu = load_run(directory(1))
        for n in (1,2,4,8,16):
            protocol, cases, methods, wall, cpu = load_run(directory(n)) if n!=1 else (ref,signals,calls,serial,serial_cpu)
            for name in ("revision","suite","executable_sha256","history_sha256"):
                if ref[name] != protocol[name]:
                    raise ValueError(f"Different {name} in {directory(n)}")
            changes = [k for k in sorted(signals.keys()|cases.keys()) if signals.get(k)!=cases.get(k)]
            method_changes = [k for k in sorted(calls.keys()|methods.keys()) if calls.get(k)!=methods.get(k)]
            rows.append(dict(suite=suite,cores=n,wall_s=wall,tree_cpu_s=cpu,linear_reference_s=serial/n,
                speedup=serial/wall,efficiency=serial/(n*wall),cases=len(cases),case_changes=changes,
                changed_native_method_sequences=method_changes,requests=sum(map(len,methods.values())),
                extra_cpu_vs_single_core_s=cpu-serial_cpu,single_core_cpu_s=serial_cpu,
                single_core_wall_s=serial))
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("matched","fixed","out"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    args.out.write_text(json.dumps(compare(args.matched,args.fixed),indent=2),encoding="utf-8")
