"""Pair stock and the frozen blocking-read prototype with one physical core per server."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

from blocking_matrix import capture_programs
from blocking_review import audit_pair
from ledger import ledger
from measure import BASE, digest, run_arm
from replay_trial_review import read, save
from verify_measurements import executable_products


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "harness", "fixed", "calibration", "historic", "out", "review", "known"):
        parser.add_argument("--"+name, required=True, type=lambda s:Path(s).resolve())
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness))
    from build_native_limit import clone_layout
    from four_core_trial import performance_cores
    from host_lock import local_experiment
    from output_audit import staged_blobs

    frozen = read(args.fixed / "matrix.json")
    args.review.mkdir(exist_ok=True, parents=True)
    with local_experiment():
        products = executable_products(args.source)
        tracked = {p:v for p,v in staged_blobs(args.source, BASE, ".").items()
                   if p != "external" and not p.startswith("external/")}
        sdks = {}
        for side, subdir in (("stock", "stock"), ("prototype", "build")):
            sdk = clone_layout(args.fixed/subdir/"Release/bin", args.out/subdir)
            for name in products:
                path = sdk/name
                if path.is_file() and path.stat().st_nlink > 1:
                    private = path.with_suffix(".private-part")
                    shutil.copyfile(path, private)
                    os.replace(private, path)
            sdks[side] = sdk
        assert digest(sdks["stock"]/"slang-test.exe") == frozen["stock"]
        assert digest(sdks["stock"]/"test-server.exe") == frozen["stock_worker"]
        assert digest(sdks["prototype"]/"slang-test-cpp.exe") == frozen["candidate"]
        assert digest(sdks["prototype"]/"test-server.exe") == frozen["worker"]
        assert all(digest(sdk/"slang-compiler.dll") == frozen["compiler"] for sdk in sdks.values())
        topo, pcores = performance_cores(8)
        physical = {}
        for cpu in sorted((c for c in topo if c["group"] == 0), key=lambda c:(-c["efficiency"], c["logical"])):
            physical.setdefault(cpu["core"], cpu["logical"])
        picks = {n:(list(physical.values())[:16] if n == 16 else pcores[:n]) for n in (1,2,4,8,16)}
        assert all(len(v) == n for n,v in picks.items())
        plans = [(suite,n) for n in (16,4,2,1) for suite in ("generated","default")]
        manifest = dict(binaries={k:frozen[k] for k in ("stock","stock_worker","candidate","worker","compiler")},
                        logical_cpus=picks, topology=topo, new_pairs=plans, eight_core_reference=str(args.fixed),
                        eight_core_pair="preselected repetition 1 from the fixed-eight-core matrix")
        mf = args.out/"matrix.json"
        if mf.is_file() and read(mf) != json.loads(json.dumps(manifest)):
            raise ValueError("Matched-core matrix inputs changed")
        save(mf, manifest)
    examples = read(args.known)["examples"]
    known = {(r["stream.bin"],r["index.bin"]):k for k,r in examples.items()}
    for suite, n in plans:
        pair = f"{suite}-{n}-r1"
        first_prototype = (n in (16,2)) != (suite == "default")
        order = ("prototype","stock") if first_prototype else ("stock","prototype")
        for side in order:
            arm = args.out/"arms"/f"{pair}-{side}"
            sdk = sdks[side]
            with local_experiment():
                if not (arm/"run.json").is_file():
                    options = ["--source",str(args.source),"--harness",str(args.harness),"--bin",str(sdk),
                               "--suite",suite,"--workers",str(n),"--physical-cores",str(n),"--out",str(arm)]
                    if side == "prototype":
                        history = args.calibration/f"resources-{suite}-8/history.json"
                        assert digest(history) == frozen["history"][suite]
                        options += ["--runner",str(sdk/"slang-test-cpp.exe"),"--order","history","--history",str(history)]
                    print("Starting",arm.name,flush=True)
                    run_arm(options)
                run, protocol = read(arm/"run.json"), read(arm/"protocol.json")
                mask = hex(sum(1 << logical for logical in picks[n]))
                assert protocol["selected_logical"] == picks[n]
                assert protocol["mask"] == mask == run["job_affinity_mask"] == run["coordinator_affinity_mask"]
                assert run["remaining_after_cleanup"] == 0 and not run.get("supervisor_intervention")
                capture_programs(arm, products)
                ledger(arm)
                print("Finished",arm.name,round(run["parent_wall_s"],2),flush=True)
        if not (args.review/pair/"pair.json").is_file():
            with local_experiment():
                audit_pair(pair,args.out/"arms",args.review,tracked,known,args.historic,products,physical_cores=n)


if __name__ == "__main__":
    main()
