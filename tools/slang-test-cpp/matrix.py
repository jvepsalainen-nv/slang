"""Run the counterbalanced workstation trial. Completed arms are immutable on resume."""
import argparse
from itertools import groupby
import hashlib
import json
from pathlib import Path
import sys
from ledger import compare, ledger
from profile_run import summarize

HERE = Path(__file__).resolve().parent

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def write(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2))
    tmp.replace(path)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "harness", "bin", "candidate", "rust", "calibration", "selection", "out"):
        p.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sys.dont_write_bytecode = True
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from measure import run_arm
    import importlib.util
    spec = importlib.util.spec_from_file_location("rust_trial_comparison", args.harness / "compare.py")
    rust_compare = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rust_compare)
    arms = []
    def add(suite, slots, rep, names, tag=None, **options):
        for name in names:
            key = f"{suite}-{slots}-{tag or ('r'+str(rep))}-{name}"
            arms.append(dict(key=key, suite=suite, slots=slots, rep=rep, name=name, **options))
    # Repetition one at all three caps supplies representative traces for the figure.
    for slots in (16, 8, 4):
        for suite in ("generated", "default"):
            names = ["stock", "prototype"]
            if (slots == 4) ^ (suite == "generated"):
                names.reverse()
            add(suite, slots, 1, names)
    for rep in range(2, 6):
        for suite in ("default", "generated"):
            names = ["stock", "prototype"]
            if (rep % 2 == 0) ^ (suite == "generated"):
                names.reverse()
            add(suite, 8, rep, names)
    for suite in ("default", "generated"):
        add(suite, 8, 1, ["rust"], tag="reference")
        add(suite, 8, 1, ["stock", "prototype"], tag="cold", cold=True)
        for policy in ("compatible", "resources"):
            add(suite, 8, 1, ["prototype"], tag=policy, policy=policy)
    for suite in ("compiler", "mixed"):
        add(suite, 8, 1, ["stock", "prototype", "rust"], tag="control")
    for rep in range(1,4):
        for samples in ((True,False) if rep%2 else (False,True)):
            add("compiler", 8, rep, ["stock", "prototype"], tag=f"overhead{rep}-{'on' if samples else 'off'}",
                samples=samples, events=samples)
    histories = {suite:args.calibration / f"resources-{suite}-8/history.json" for suite in ("default", "generated")}
    manifest = dict(candidate=sha(args.candidate), stock=sha(args.bin / "slang-test.exe"),
                    rust=sha(args.rust), histories={s:sha(h) for s,h in histories.items()},
                    compiler_files=sha(args.selection), affinity="same 8 physical performance cores in every arm",
                    protocol="warm OS, fresh fixtures and workers, default retries except compiler-only",
                    primary_policy="history", arms=arms)
    protocol = args.out / "matrix.json"
    if protocol.exists():
        if json.loads(protocol.read_text()) != manifest:
            raise ValueError("Frozen experiment inputs differ. Use a new destination.")
    else:
        write(protocol, manifest)
    done=[]
    for _, cohort in groupby(arms, key=lambda a: a["key"].rsplit("-", 1)[0]):
        with local_experiment():
            for arm in cohort:
                key, name, suite = arm["key"], arm["name"], arm["suite"]
                dest = args.out / key
                if not (dest / "run.json").exists():
                    cli = ["--source", str(args.source),
                           "--harness", str(args.harness), "--bin", str(args.bin), "--out", str(dest),
                           "--workers", str(arm["slots"]), "--suite", suite]
                    if suite == "compiler":
                        cli += ["--compiler-files", str(args.selection)]
                    if name == "prototype":
                        order = arm.get("policy", "history" if suite in histories else "resources")
                        cli += ["--runner", str(args.candidate), "--order", order]
                        if order == "history":
                            cli += ["--history", str(histories[suite])]
                    elif name == "rust":
                        cli += ["--runner", str(args.rust), "--rust"]
                    if arm.get("cold"): cli += ["--cold"]
                    if not arm.get("samples", True): cli += ["--no-samples"]
                    if not arm.get("events", True): cli += ["--no-events"]
                    print("Starting", key, flush=True)
                    run_arm(cli)
                with local_experiment():
                    metric = json.loads((dest / "run.json").read_text())
                    if metric.get("remaining_after_cleanup") != 0 or metric.get("supervisor_intervention"):
                        raise RuntimeError(f"Unverified run completion in {key}")
                    if name != "rust":
                        ledger(dest)
                    if arm.get("samples", True) and name != "rust":
                        profile=summarize(dest)
                        write(dest / "profile.json",profile)
                    stock_dir = args.out / (key.rsplit("-",1)[0] + "-stock")
                    proto_dir = args.out / (key.rsplit("-",1)[0] + "-prototype")
                    if (stock_dir / "run.json").exists() and (proto_dir / "run.json").exists():
                        compare(stock_dir, proto_dir)
                    if name == "rust":
                        if not (stock_dir / "run.json").exists():
                            stock_dir = args.out / f"{suite}-8-r1-stock"
                        rust_compare.compare(stock_dir / "run.log", dest / "rust-events.jsonl", dest / "parity")
                    done.append(dict(key=key, elapsed_s=metric["parent_wall_s"], exit=metric["exit_code"]))
                    write(args.out / "progress.json",done)
                    print("Finished",key,round(metric["parent_wall_s"],2),flush=True)


if __name__ == "__main__":
    main()
