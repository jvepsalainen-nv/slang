"""Compare stock and the candidate on one P-core and on eight P-cores plus eight E-cores."""
import argparse
import json
from pathlib import Path
import sys

from ledger import compare
from measure import digest, run_arm
from profile_run import cpu_bins


def read(path):
    return json.loads(path.read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "harness", "bin", "candidate", "calibration", "selection", "out"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    schedule = [(suite, cores) for suite in ("mixed", "compiler", "generated", "default")
                for cores in (16, 1)]
    manifest = dict(candidate=digest(args.candidate), stock=digest(args.bin/"slang-test.exe"),
                    schedule=schedule, worker_count="one per allocated physical core",
                    selection=digest(args.selection))
    protocol = args.out/"experiment.json"
    frozen = json.dumps(manifest, indent=2)
    if protocol.exists() and protocol.read_text() != frozen:
        raise ValueError("Frozen experiment inputs differ")
    protocol.write_text(frozen)
    summary = []
    for suite, cores in schedule:
        with local_experiment():
            runners = ["stock", "prototype"]
            if (suite in ("compiler", "default")) ^ (cores == 1):
                runners.reverse()
            rows = {}
            for runner in runners:
                dest = args.out/f"{suite}-{cores}-{runner}"
                if not (dest/"run.json").exists():
                    cli = ["--source",args.source,"--harness",args.harness,"--bin",args.bin,"--out",dest,
                           "--physical-cores",cores,"--workers",cores,"--suite",suite]
                    if runner == "prototype":
                        cli += ["--runner",args.candidate]
                        if suite in ("generated", "default"):
                            cli += ["--order","history","--history",args.calibration/f"resources-{suite}-8/history.json"]
                        else:
                            cli += ["--order","resources"]
                    if suite == "compiler":
                        cli += ["--compiler-files",args.selection]
                    print("Starting",dest.name,flush=True)
                    run_arm(list(map(str,cli)))
                run = read(dest/"run.json")
                if run["remaining_after_cleanup"] or run.get("supervisor_intervention"):
                    raise RuntimeError(f"Incomplete run {dest}")
                bins = cpu_bins(read(dest/"run.activity.json"),run)
                wall = run["parent_wall_s"]
                used = (run["tree_kernel_cpu_s"] + run["tree_user_cpu_s"])/wall
                rows[runner] = dict(seconds=wall, mean_cores=used, mean_percent=100*used/cores,
                                    seconds_above_95_percent=sum(b["seconds"] for b in bins if b["cores"] >= .95*cores),
                                    peak_GiB=run["peak_job_commit_bytes"]/2**30, exit=run["exit_code"],
                                    surviving_descendants=run["surviving_descendants"])
            stock = args.out/f"{suite}-{cores}-stock"
            candidate = args.out/f"{suite}-{cores}-prototype"
            compare(stock,candidate)
            result = dict(suite=suite,cores=cores,workers=cores,runs=rows,differences=read(candidate/"differences.json"))
            summary.append(result)
            (args.out/"progress.json").write_text(json.dumps(summary, indent=2))
            print(json.dumps(result),flush=True)


if __name__ == "__main__":
    main()
