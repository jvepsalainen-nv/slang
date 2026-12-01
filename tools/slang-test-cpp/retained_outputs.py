"""Audit retained fixture changes against the staged revision and compare two completed arms."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("left", "right", "out", "harness", "repo"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    args = parser.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from output_audit import normalized, retained_files, staged_blobs
    runs = [args.left, args.right]
    for path in runs:
        assert (path / "run.json").is_file(), path
    protocols = [json.loads((p / "protocol.json").read_text()) for p in runs]
    left, right = protocols
    assert (left["revision"], left["suite"]) == (right["revision"], right["suite"])
    subtree = {"generated": "docs/generated/tests", "default": "tests"}[left["suite"]]
    fixtures = [Path(p["fixture"]) for p in protocols]
    assert all((f / subtree).is_dir() for f in fixtures)
    args.out.mkdir(parents=True, exist_ok=False)
    with local_experiment():
        tracked = staged_blobs(args.repo, left["revision"], subtree)
        sides = [retained_files(f, subtree, tracked) for f in fixtures]
        counts = Counter()
        differing = []
        with gzip.open(args.out / "paths.jsonl.gz", "wt", encoding="utf-8") as stream:
            for name in sorted(sides[0].keys() | sides[1].keys()):
                a, b = [side.get(name) for side in sides]
                if a is None:
                    classification = "right-only"
                elif b is None:
                    classification = "left-only"
                elif a == b:
                    classification = "identical"
                else:
                    classification = "different"
                    if (a["change"] == b["change"] and a["change"] != "absent"
                            and max(a["bytes"], b["bytes"]) <= 16 * 1024 * 1024):
                        one = normalized(fixtures[0] / name, fixtures[0])
                        if one is not None and one == normalized(fixtures[1] / name, fixtures[1]):
                            classification = "equivalent-text"
                counts[classification] += 1
                row = dict(path=name, left=a, right=b, classification=classification)
                if classification not in ("identical", "equivalent-text"):
                    differing.append(row)
                stream.write(json.dumps(row) + "\n")
        report = dict(revision=left["revision"], subtree=subtree, tracked=len(tracked),
                      arms=[p.name for p in runs], counts=counts, differences=differing)
        (args.out / "summary.json").write_text(json.dumps(report, indent=2))
        print(report["arms"], counts)


if __name__ == "__main__":
    main()
