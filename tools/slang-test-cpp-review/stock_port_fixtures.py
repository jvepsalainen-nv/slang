"""Compare retained fixture files, including changes to tracked source and native output metadata."""

from collections import Counter
import gzip
import json
from pathlib import Path
from types import SimpleNamespace

from blocking_summary import classify_outputs
from layout_literal import compare as pointer_compare
from replay_trial_review import read, save
from triage_outputs import analyze


def inventory(directory, tracked, dest):
    from output_audit import retained_files

    protocol = read(directory / "protocol.json")
    fixture = Path(protocol["fixture"])
    changes = retained_files(fixture, ".", tracked)
    with gzip.open(dest, "wt", encoding="utf-8") as out:
        for path, entry in sorted(changes.items()):
            out.write(json.dumps(dict(path=path, **entry)) + "\n")
    return changes


def compare_fixture(left, right, repeat, inventories, work, producers):
    from output_audit import normalized

    protocols = [read(d / "protocol.json") for d in (left, right)]
    roots = [Path(p["fixture"]) for p in protocols]
    sdks = [Path(p["command"][0]).parent for p in protocols]
    a, b = [inventories[path] for path in (left, right)]
    counts, differences = Counter(), []
    replay_dirs = {".slang-replays", ".slang-replays-test", ".slang-replays-fs-test"}
    for path in sorted(a.keys() | b.keys()):
        if path.split("/", 1)[0] in replay_dirs:
            continue
        x, y = a.get(path), b.get(path)
        if x == y:
            counts["same bytes and change"] += 1
            continue
        if (
            x
            and y
            and x["change"] == y["change"]
            and x["change"] != "absent"
            and max(x["bytes"], y["bytes"]) <= 16 * 1024**2
        ):
            text = normalized(roots[0] / path, roots[0])
            if text is not None and text == normalized(roots[1] / path, roots[1]):
                counts["equivalent text"] += 1
                continue
            if path.endswith("/embed-downstream-ir-spirv.slang-module"):
                parsed = pointer_compare([r / path for r in roots])
                if (
                    parsed[0]["sha256_with_pointer_zeroed"]
                    == parsed[1]["sha256_with_pointer_zeroed"]
                ):
                    counts["identical after verified declaration pointer"] += 1
                    continue
        differences.append(dict(path=path, left=x, right=y))
    work.mkdir(parents=True, exist_ok=True)
    save(work / "summary.json", dict(differences=differences))
    analyze(SimpleNamespace(left=left, right=right, repeat=repeat, audit=work, out=work))
    detail = read(work / "summary.json")
    save(work / "output-triage.json", detail)
    residual = {row["path"]: row for row in classify_outputs(work, roots, sdks, producers)}
    rows = [residual.get(row["path"], row) for row in detail["rows"]]
    counts.update(row["classification"] for row in rows)
    return dict(counts=counts, detail=rows)
