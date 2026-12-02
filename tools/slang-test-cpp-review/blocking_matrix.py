"""Run the Windows default-input rollout matrix with frozen stock and independent fixtures."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from ledger import ledger
from measure import digest, run_arm
from pe_product_audit import identify
from verify_measurements import executable_products


def schedule():
    # Preselect repetition one for the charts. Alternate the first runner and
    # keep the extra primary repetitions distinct from the scaling controls.
    pairs = [(suite, slots, 1) for slots in (8, 1, 2, 4, 16) for suite in ("generated", "default")]
    pairs += [(suite, 8, rep) for rep in range(2, 6) for suite in ("generated","default")]
    for suite, slots, rep in pairs:
        trial_first = ((slots in (2,8)) ^ (suite=="default") ^ (rep%2==0))
        for side in (("prototype","stock") if trial_first else ("stock","prototype")):
            yield f"{suite}-{slots}-r{rep}-{side}",suite,slots,side


def capture_programs(arm, products):
    """Snapshot SDK test products before another arm can overwrite them."""
    snapshot = arm / "programs.json"
    if snapshot.exists():
        return
    run = json.loads((arm / "run.json").read_bytes())
    protocol = json.loads((arm / "protocol.json").read_bytes())
    sdk = Path(protocol["command"][0]).parent
    start = run["launch_utc_ns"]
    end = start + round(run["verified_tree_empty_s"] * 1e9)
    rows = {}
    for name in sorted(products):
        path = sdk / name
        if not path.is_file():
            continue
        stamp = path.stat().st_mtime_ns
        if stamp > end + 10_000_000:
            raise ValueError(f"{name} was overwritten before capture for {arm.name}")
        if stamp < start:
            continue
        image = path.read_bytes()
        rows[name] = dict(modified_ns=stamp, **identify(image))
        retained = arm / "native-programs"
        retained.mkdir(exist_ok=True)
        (retained / name).write_bytes(image)
    temporary = snapshot.with_suffix(".tmp")
    temporary.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    temporary.replace(snapshot)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("source","harness","baseline","calibration","out"):
        p.add_argument("--"+key,required=True,type=lambda s:Path(s).resolve())
    args = p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from build_native_limit import clone_layout
    out = args.out
    candidate = out/"build/Release/bin"
    with local_experiment():
        stock = clone_layout(args.baseline,out/"stock")
        assert digest(stock/"test-server.exe") == "30c3ea69b37eab0a9e668759bd565e41451e0dc311d80703edce29c3e3728a25"
        assert digest(candidate/"test-server.exe") != digest(stock/"test-server.exe")
        assert digest(candidate/"slang-compiler.dll") == digest(stock/"slang-compiler.dll")
        # EXECUTABLE directives may overwrite products installed by earlier experiments.
        products = executable_products(args.source)
        for name in products:
            for sdk in (stock,candidate):
                f = sdk/name
                if f.is_file() and f.stat().st_nlink>1:
                    private = f.with_suffix(".trial-part")
                    shutil.copyfile(f,private)
                    os.replace(private,f)
        order = list(schedule())
        frozen = dict(arms=[a[0] for a in order],candidate=digest(candidate/"slang-test-cpp.exe"),
                      worker=digest(candidate/"test-server.exe"),stock=digest(stock/"slang-test.exe"),
                      stock_worker=digest(stock/"test-server.exe"),compiler=digest(stock/"slang-compiler.dll"),
                      history={s:digest(args.calibration/f"resources-{s}-8/history.json") for s in ("default","generated")})
        manifest = out/"matrix.json"
        if manifest.exists() and json.loads(manifest.read_bytes()) != frozen:
            raise ValueError("Frozen matrix changed")
        manifest.write_text(json.dumps(frozen,indent=2))
    for key,suite,slots,side in order:
        arm = out/"arms"/key
        if not (arm/"run.json").exists():
            sdk = candidate if side=="prototype" else stock
            opts = ["--source",str(args.source),"--bin",str(sdk),"--harness",str(args.harness),
                    "--out",str(arm),"--suite",suite,"--workers",str(slots),"--physical-cores","8"]
            if side=="prototype":
                opts.extend(["--runner",str(sdk/"slang-test-cpp.exe"),"--order","history","--history",
                             str(args.calibration/f"resources-{suite}-8/history.json")])
            print("Starting",key,flush=True)
            run_arm(opts)
        with local_experiment():
            r=json.loads((arm/"run.json").read_bytes())
            assert r["remaining_after_cleanup"]==0 and r["job_affinity_mask"]=="0xc03c03", key
            capture_programs(arm, products)
            if not (arm/"cases-summary.json").exists():
                ledger(arm)
            print("Finished",key,round(r["parent_wall_s"],2),r["exit_code"],flush=True)


if __name__=="__main__":
    main()
