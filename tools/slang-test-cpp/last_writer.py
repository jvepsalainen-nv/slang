"""Identify the last writer of each shared linked output by reproducing both producers on stock."""
import argparse
import hashlib
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source","stock","harness","paths","out"):
        parser.add_argument("--"+name,type=lambda s:Path(s).resolve(),required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    from stage import stage
    from trial_sampler import measure
    from ledger import ledger
    control = json.loads((args.paths/"summary.json").read_text())
    fixture = Path(control["scratch"])/"suite"
    if fixture.exists() or not (fixture.parent/"retired-2").is_dir():
        raise ValueError("The fixed-path control must have retired its final fixture")
    artifacts = ["tests/library/linked.spirv","tests/library/linked.dxil"]
    matches = {}
    with local_experiment():
        mask = sum(1<<n for n in performance_cores(8)[1])
        for artifact in artifacts:
            fingerprints = {}
            for owner in control["output_sources"][artifact]:
                arm = args.out/Path(owner).stem
                arm.mkdir()
                stage(args.source,fixture)
                cli = [str(args.stock),"-use-test-server","-server-count","1",owner]
                measure(fixture,arm/"run",cli,affinity=mask,deadline_s=90)
                rows=ledger(arm)
                if not rows or any(row["final"]!="pass" for row in rows.values()):
                    raise ValueError(f"Single native producer failed: {owner}")
                fingerprint = hashlib.sha256((fixture/artifact).read_bytes()).hexdigest()
                fingerprints[owner] = fingerprint
                dest = fixture.parent/("single-"+Path(owner).stem)
                if dest.exists() or dest.parent!=fixture.parent:
                    raise ValueError("Unexpected private scratch destination")
                fixture.rename(dest)
            matches[artifact] = dict(producers=fingerprints,arms=[
                dict(runner=row["arm"],sha256=row["hashes"][artifact],
                     matches=[key for key,v in fingerprints.items() if v==row["hashes"][artifact]])
                for row in control["arms"]])
        (args.out/"summary.json").write_text(json.dumps(matches,indent=2))


if __name__ == "__main__":
    main()
