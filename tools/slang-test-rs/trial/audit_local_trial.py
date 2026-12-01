"""Inventory the local decision evidence, including incomplete experiments and negative results."""
import argparse
import json
from pathlib import Path


def audit(root):
    checks = []

    def evidence(label, paths, inspect=None):
        absent = [name for name in paths if not (root/name).is_file()]
        result = dict(check=label, files=paths, missing=absent)
        if not absent and inspect is not None:
            try:
                details = inspect()
                result["observed"] = details
            except (ValueError, KeyError, TypeError, IndexError, AssertionError, OSError) as exc:
                result["invalid"] = repr(exc)
        checks.append(result)

    def read(name):
        return json.loads((root/name).read_text(encoding="utf-8-sig"))

    def round_info(folder, suite, workers, platform):
        inputs = read(folder+"/inputs.json")
        assert inputs["suite"]==suite and inputs["workers"]==workers
        assert inputs["bounded_gpu_limit"]==workers
        assert inputs["revision"]=="783706505ad5635cde24d2f59e6f393bc52d4e95"
        assert sorted(inputs["order"])==list("ABC")
        observed = {"order":inputs["order"], "workers":workers}
        for arm in "ABC":
            metric = read(folder+"/"+arm+".json")
            mem_key = "peak_job_commit_bytes" if platform=="windows" else "memory_peak_bytes"
            assert metric[mem_key]>0 and 0<metric["parent_wall_s"]<=metric["wall_s"]
            command = metric["command"]
            assert command[command.index("-server-count")+1]==str(workers)
            assert "-disable-retries" not in command
            if suite=="docs":
                assert command[command.index("-test-dir")+1]=="docs/generated/tests"
                assert command[command.index("-expected-failure-list")+1]=="docs/generated/tests/_meta/expected-failures.txt"
            if arm=="C":
                assert command[command.index("--batch-size")+1]=="128"
                assert command[command.index("--gpu-workers")+1]==str(workers)
            observed[arm] = {"exit":metric["exit_code"],"command_s":metric["parent_wall_s"],"peak_bytes":metric[mem_key]}
        for arm in "BC":
            parity=read(folder+"/parity-"+arm+".json")
            assert parity["native_final_ids"]>0 and parity["rust_final_ids"]>0
            observed[arm]["case_differences"]=parity["issues"]
        return observed

    for platform, label, suite, workers in (("windows","full","default",8),("windows","docs","docs",4),
                                            ("linux","cpu","cpu",8),("linux","docs","docs",4)):
        for i in range(1,6):
            folder=f"repeat-{platform}-{label}-{i}"
            names=["inputs.json","A.json","B.json","C.json","A.log","B-events.jsonl","C-events.jsonl",
                   "parity-B.json","parity-C.json","parity-B.jsonl","parity-C.jsonl"]
            evidence(folder,[folder+"/"+name for name in names],lambda:round_info(folder,suite,workers,platform))

    for folder, workers, rounds in (("matched-full",(4,8,16),2),("matched-docs",(8,16),2),
                                    ("matched-compiler-tree",(4,8,16),3)):
        for n in range(1,rounds):
            for w in workers:
                evidence(f"{folder} round {n} at {w}",[f"{folder}/{n}-{arm}{w}.json" for arm in "AB"]+
                         [f"{folder}/{n}-parity-{w}.json",f"{folder}/{n}-parity-{w}.jsonl"])

    for folder in ("local-slice","local-mixed-batches"):
        def verify_slice():
            trial=read(folder+"/results.json")
            counts={arm:sum(r["arm"]==arm for r in trial["rows"]) for arm in "ABCN"}
            assert set(counts.values())=={5}
            return dict(repetitions=counts, expected_ids=trial["expected_ids"],
                        matched_verdicts=sum(r["matches_native_verdicts"] for r in trial["rows"]))
        evidence(folder,[folder+"/results.json"],verify_slice)

    def capped():
        rows=read("matched-class/results.json")
        assert {r["arm"] for r in rows}=={"A","B"}
        observed=next(r for r in rows if r["arm"]=="A")["native_gpu_observed"]
        assert observed["limit"]==observed["peak"]==4
        return observed
    evidence("Eight workers, four GPU permits in both implementations",
             ["native-limit-build/build-inputs.json","matched-class/native-uncapped.json","matched-class/results.json",
              "matched-class/1-parity-8.json","matched-class/parity-native-uncapped.json"],capped)
    evidence("Four physical cores, clean repetition",["four-workers/pinned-repeat/A4.json",
             "four-workers/pinned/B4.json","four-workers/pinned-repeat/parity.json","four-workers/comparison.md"],
             lambda:{"C++ mask":read("four-workers/pinned-repeat/A4.json")["job_affinity_mask"],
                     "Rust mask":read("four-workers/pinned/B4.json")["job_affinity_mask"]})
    evidence("Four worker profiles, unrestricted CPUs",["four-workers/unrestricted/A4.json",
             "four-workers/unrestricted/B4.json","four-workers/unrestricted/parity.json","cpp-rust-runtime.png"])
    evidence("Full Windows schedule-order experiment",["schedule-order/1-differences.json","schedule-order/2-differences.json",
             "schedule-order/results.json","ideal-runtime.md","runtime-phases.md"])
    for folder in ("abort-frozen","controls-frozen","transport-frozen","linux-controls-frozen","linux-transport-frozen","linux-oom-frozen"):
        evidence(folder,[folder+"/summary.json"])
    evidence("Local unfiltered Windows and Linux comparisons",
             [f"local-{platform}-default/{name}" for platform in ("windows","linux") for name in
              ("A.json","B.json","C.json","parity-B.json","parity-C.json")])
    evidence("Worker stdout reproduction",["worker-stdout/utf8Decode.wire.json","worker-stdout/ValidateWithDownstreamCompiler.wire.json"])
    evidence("Post-trial checker and discovery reproduction",["candidate-repairs/verified.json"])
    evidence("Local switch to Rust and back to C++",["selector-check/verified.json"])
    evidence("Retained outputs",["retained-outputs.md","matched-full/retained-outputs.jsonl","matched-docs/retained-outputs.jsonl"])
    evidence("Adapters and historical CI inventory",["adapters-windows.log","adapters-linux.log","ci-matrix.json","pinned-jobs.tsv"])
    missing=[r["check"] for r in checks if r["missing"] or "invalid" in r]
    return dict(complete_local_evidence=not missing, outstanding=missing, checks=checks,
                scope="One local Windows/WSL workstation. Historical CI data is a coverage reference. The release gate remains C++.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    args=parser.parse_args()
    result=audit(args.root)
    (args.root/"local-evidence-audit.json").write_text(json.dumps(result,indent=2))
    print(json.dumps({key:result[key] for key in ("complete_local_evidence","outstanding")},indent=2))
