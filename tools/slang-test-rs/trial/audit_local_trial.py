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

    for platform, label, suite in (("windows","full","default"),("linux","cpu","cpu")):
        folder=f"first-run-{platform}-{label}"
        def verify_first():
            observed=round_info(folder,suite,8,platform)
            roots=[]
            for arm in "ABC":
                cache=read(f"{folder}/{arm}-first-run.json")
                assert cache["initial_files"]==0 and set(cache["retained_files"])=={"temp","cuda","gl","xdg"}
                assert set(cache["environment"])=={"TMP","TEMP","TMPDIR","CUDA_CACHE_PATH","__GL_SHADER_DISK_CACHE_PATH","XDG_CACHE_HOME"}
                roots.append(set(cache["environment"].values()))
            assert sum(map(len,roots))==len(set.union(*roots))
            return observed
        evidence(folder,["first-run-protocol.json",folder+"/inputs.json",
                         *(f"{folder}/{arm}{suffix}" for arm in "ABC" for suffix in (".json","-first-run.json")),
                         *(f"{folder}/parity-{arm}{suffix}" for arm in "BC" for suffix in (".json",".jsonl"))],verify_first)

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
        calibration=read("matched-class/calibration.json")
        assert read("matched-class/native-uncapped.json")["exit_code"] in (0,1)
        assert calibration["stock_ids"]==calibration["rebuilt_ids"]>0
        assert not any(calibration[key] for key in ("missing","extra","repeated"))
        assert {r["arm"] for r in rows}=={"A","B"}
        observed=next(r for r in rows if r["arm"]=="A")["native_gpu_observed"]
        assert observed["limit"]==observed["peak"]==4
        return dict(gpu=observed, uncapped_verdict_changes=calibration["changed_verdicts"])
    evidence("Eight workers, four GPU permits in both implementations",
            ["native-limit-build/build-inputs.json","matched-class/native-uncapped.json","matched-class/calibration.json","matched-class/results.json",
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
    def bounded_faults():
        results=read("bounded-worker-faults/summary.json")
        assert results["transient"]==results["same-order"]
        assert results["transient"]["transport_replays"]!=results["different-order"]["transport_replays"]
        assert len(results["repeated"]["transport_replays"])==6 and results["repeated"]["exit"]==1
        bad=results["bad-result-on-replay"]
        assert bad["exit"]==1 and bad["final"][bad["transport_replays"][0]]=="failed"
        return {name:{"exit":r["exit"],"final_ids":len(r["final"]),"replayed":r["transport_replays"]} for name,r in results.items()}
    evidence("Bounded-batch worker loss, replay identity and output checking",
             ["bounded-worker-faults/protocol.json","bounded-worker-faults/summary.json"],bounded_faults)
    evidence("Local unfiltered Windows and Linux comparisons",
             [f"local-{platform}-default/{name}" for platform in ("windows","linux") for name in
              ("A.json","B.json","C.json","parity-B.json","parity-C.json")])
    evidence("Worker stdout reproduction",["worker-stdout/utf8Decode.wire.json","worker-stdout/ValidateWithDownstreamCompiler.wire.json"])
    def native_replays():
        protocol=read("natural-worker-faults/protocol.json")
        observed=read("natural-worker-faults/results.json")
        assert protocol["fault_injection"] is False and protocol["fresh_worker_per_case"]
        keys={"control", *(Path(case).stem for case in protocol["cases"])}
        assert set(observed)==keys and observed["control"]["exit"]==0 and 1 in observed["control"]["reply_ids"]
        for key in keys:
            metric=read(f"natural-worker-faults/{key}-supervisor.json")
            assert metric["exit_code"]==0 and metric["surviving_descendants"]==0
        return {key:{"exit":r["exit_hex"],"reply_ids":r.get("reply_ids",[]),"unpaired_surrogate":r.get("contains_unpaired_surrogate")} for key,r in observed.items()}
    evidence("Natural compiler request replay against fresh native workers",
             ["natural-worker-faults/protocol.json","natural-worker-faults/results.json"],native_replays)
    def replay_directories():
        rows=read("replay-directory-race/observations.json")
        summary=read("replay-directory-race/summary.json")
        reps=summary["repetitions"]
        assert reps==12 and len(rows)==3*reps
        assert set(summary["failures"])=={"sequential-shared","parallel-shared","parallel-isolated"}
        for mode,failures in summary["failures"].items():
            group=[r for r in rows if r["mode"]==mode]
            assert {r["repetition"] for r in group}==set(range(reps))
            for case,n in failures.items():
                responses=[r["responses"][case] for r in group]
                assert n==sum(r["outcome"]!="passed" for r in responses)
                for r in responses:
                    if r["outcome"]=="passed":
                        assert r["exit"]==0 and r["unframed_bytes"]==0 and r["reply"]["returnCode"]==0
                    else:
                        assert r["stdout_hex"] is not None
        return summary
    evidence("Shared replay-directory native unit controls",
             ["replay-directory-race/summary.json","replay-directory-race/observations.json",
              "replay-directory-race/protocol.json","replay-directory-race/supervisor.json"],replay_directories)
    def repairs():
        summary=read("candidate-repairs/verified.json")
        parity=read("candidate-repairs/repaired-parity.json")
        assert parity["issues"]=={} and parity["native"]==parity["rust"]
        assert summary["verified_final_ids"]==parity["native_final_ids"]==parity["rust_final_ids"]
        return dict(ids=summary["verified_final_ids"],first_and_final_differences=parity["issues"],
                    outcomes=parity["rust"],binary_sha256=summary["candidate_sha256"])
    evidence("Post-trial checker and discovery reproduction",
             ["candidate-repairs/verified.json","candidate-repairs/repaired-parity.json",
              "candidate-repairs/repaired-parity.jsonl","candidate-repairs/native.log"],repairs)
    for suite,workers,order in (("default",8,"BA"),("docs",4,"AB")):
        folder="repaired-windows-"+suite
        def verify_repaired_suite():
            config=read(folder+"/inputs.json")
            assert (config["suite"],config["order"],config["workers"])==(suite,order,workers)
            expected=read("candidate-repairs/verified.json")["candidate_sha256"]
            command=read(folder+"/B.json")["command"]
            assert config["hashes"][command[0]]==expected
            parity=read(folder+"/parity-B.json")
            assert parity["native_final_ids"]>0 and parity["rust_final_ids"]>0
            return dict(ids=parity["rust_final_ids"],native_ids=parity["native_final_ids"],differences=parity["issues"])
        evidence(folder,[folder+"/"+name for name in ("inputs.json","A.json","B.json","A.log","B-events.jsonl",
                                                     "parity-B.json","parity-B.jsonl")],verify_repaired_suite)
    evidence("Local switch to Rust and back to C++",["selector-check/verified.json"])
    for suite in ("docs","default"):
        for workers in (4,8,16):
            folder=f"startup-scheduling/{suite}-{workers}"
            def verify_startup():
                rows=read(folder+"/results.json")
                assert set(rows)=={"cpp","serial","readers","mixed"}
                assert len({rows[r]["manifest_sha256"] for r in ("serial","readers","mixed")})==1
                assert all(row["seconds"]>0 and row["peak_gib"]>0 for row in rows.values())
                for mode in rows:
                    metric=read(folder+"/"+mode+".json")
                    cmd=metric["command"]
                    assert cmd[cmd.index("-server-count")+1]==str(workers)
                    assert ("-test-dir" in cmd)==(suite=="docs")
                    assert ("--schedule-order" in cmd)==(mode=="mixed")
                    assert "-disable-retries" not in cmd
                    if mode!="cpp":
                        assert rows[mode]["rust_ids"]==rows["serial"]["rust_ids"]
                        assert rows[mode]["native_ids"]==rows["serial"]["native_ids"]
                return {mode:row["seconds"] for mode,row in rows.items()}
            evidence(folder,[folder+"/results.json",*[folder+"/parity-"+mode+".jsonl" for mode in ("serial","readers","mixed")]],verify_startup)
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
