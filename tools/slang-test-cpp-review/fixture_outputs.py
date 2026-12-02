"""Compare retained files across complete staged fixtures in the frozen matrix."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import re
import sys


def read(path):
    return json.loads(path.read_bytes())


def replay_sessions(changes):
    """Group retained files by native timestamp folder, preserving duplicate sessions and all bytes."""
    roots = {".slang-replays", ".slang-replays-test", ".slang-replays-fs-test"}
    sessions = defaultdict(list)
    for path, entry in changes.items():
        parts = path.split("/", 2)
        if (len(parts) == 3 and parts[0] in roots and
                re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{3}(?:-[0-9a-f]{8})?", parts[1])):
            sessions[(parts[0], parts[1])].append((parts[2], entry["change"], entry["git_blob"], entry.get("bytes")))
    counts = defaultdict(Counter)
    for (root, _), files in sessions.items():
        counts[root][tuple(sorted(files))] += 1
    return counts


def compare_replays(left, right):
    before, after = replay_sessions(left), replay_sessions(right)
    result = {}
    for root in sorted(before.keys() | after.keys()):
        stock, candidate = before[root], after[root]
        result[root] = dict(stock_sessions=stock.total(), candidate_sessions=candidate.total(),
                            byte_identical_sessions=(stock & candidate).total(),
                            unmatched_stock=(stock-candidate).total(), unmatched_candidate=(candidate-stock).total())
    return result


def write_report(summary, out):
    comparisons = summary["comparisons"]
    lines = ["# Retained outputs across complete fixtures", "",
             f"The audit scanned {summary['arms']} staged fixtures at revision "
             f"`{summary['revision']}`. The table lists one row per comparison. "
             f"The staged baseline contained {summary['staged_files']:,} files after excluding the external "
             "dependency junction. Each run ledger records paths created, modified or removed relative "
             "to that baseline. A path present in both ledgers is identical when its change type and "
             "retained bytes match. Files unchanged in both fixtures contribute zero to these counts.", "",
             "The final column counts differences outside the selected test tree, including replay "
             "recordings created by native units. The generated suite selects `docs/generated/tests/` "
             "and the other suites select `tests/`. Paths containing a timestamp or a fixture-specific "
             "name can appear in only one run. Each row links to both underlying file ledgers.", "",
             "| Compared run | Reference | Identical changes | Different at same path | "
             "Changed only in reference | Changed only in compared run | Differences outside test tree |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for key, row in sorted(comparisons.items()):
        counts = row["counts"]
        outside = row.get("outside_selected_test_tree")
        outside_count = "—" if outside is None else f"{sum(n for reason,n in outside.items() if reason != 'identical'):,}"
        ref = row["stock"]
        lines.append(f"| [{key}]({key}.jsonl.gz) | [{ref}]({ref}.jsonl.gz) | "
                     f"{counts.get('identical', 0):,} | {counts.get('different', 0):,} | "
                     f"{counts.get('stock_only_change', 0):,} | "
                     f"{counts.get('candidate_only_change', 0):,} | {outside_count} |")
    if any(comparisons.get(f"{suite}-8-r1-prototype", {}).get("timestamped_replay_sessions")
           for suite in ("default", "generated")):
        lines += ["", "## Comparing replay sessions across timestamps", "",
                  "Two sessions match when every relative member name, change type, blob ID and recorded "
                  "length agrees after removing the timestamp directory. Duplicate sessions count separately. "
                  "Identical bytes establish that two runs retained the same recording. Checking a recording "
                  "for correctness also requires validating its calls and indices. The table shows the "
                  "preselected eight-worker pairs for the default and generated suites. The JSON summary "
                  "contains every comparison.", "",
                  "| Suite | Replay directory | Stock sessions | C++ prototype sessions | Matched byte-for-byte |",
                  "|---|---|---:|---:|---:|"]
        for suite in ("default", "generated"):
            row = comparisons.get(f"{suite}-8-r1-prototype", {})
            for directory, counts in sorted(row.get("timestamped_replay_sessions", {}).items()):
                lines.append(f"| {suite} | `{directory}` | {counts['stock_sessions']} | "
                             f"{counts['candidate_sessions']} | {counts['byte_identical_sessions']} |")
    lines += ["", "[Pair counts and session comparisons](summary.json) · "
              "[Per-path differences](differences.jsonl.gz)"]
    (out / "README.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


def compare(matrix, repo, out, harness, requested):
    sys.path.append(str(harness))
    from host_lock import local_experiment
    from output_audit import retained_files, staged_blobs

    manifest = read(matrix / "matrix.json")
    arms = {arm["key"]: arm for arm in manifest["arms"]}
    keys = requested or list(arms)
    references = {}
    for key in keys:
        arm = arms[key]
        if arm["name"] == "stock":
            # Compare normal eight-worker stock repetitions with stock's own first run.
            if re.fullmatch(r"(default|generated)-8-r[2-5]-stock", key):
                references[key] = f"{arm['suite']}-8-r1-stock"
            continue
        ref = key.rsplit("-", 1)[0] + "-stock"
        if ref not in arms:
            ref = f"{arm['suite']}-8-r1-stock"
        references[key] = ref
    if not references:
        raise ValueError("Select a candidate arm or an eight-worker stock repetition from r2 through r5")
    needed = set(references) | set(references.values())
    completed = {arm["key"] for arm in read(matrix / "progress.json")}
    if needed - completed:
        raise ValueError(f"Unfinished arms: {sorted(needed - completed)}")

    out.mkdir(parents=True, exist_ok=True)
    revisions = {read(matrix / key / "protocol.json")["revision"] for key in needed}
    if len(revisions) != 1:
        raise ValueError(f"Expected one staged revision, got {revisions}")
    revision = revisions.pop()
    with local_experiment():
        tracked = staged_blobs(repo, revision, ".")
        # stage.py excludes external from git archive and installs a junction in its place.
        tracked = {p: blob for p, blob in tracked.items() if not p.startswith("external/") and p != "external"}

    changes = {}
    for key in sorted(needed):
        protocol = read(matrix / key / "protocol.json")
        fixture = Path(protocol["fixture"])
        if not (fixture / "external").is_junction() or not (fixture / "tests").is_dir():
            raise ValueError(f"Missing staged Windows fixture for {key}: {fixture}")
        with local_experiment():
            changes[key] = retained_files(fixture, ".", tracked)
            path = out / (key + ".jsonl.gz")
            with gzip.open(path.with_suffix(".tmp"), "wt", encoding="utf-8") as stream:
                for name, value in sorted(changes[key].items()):
                    stream.write(json.dumps(dict(path=name, **value)) + "\n")
            path.with_suffix(".tmp").replace(path)

    counts = {}
    diff_path = out / "differences.jsonl.gz"
    with local_experiment(), gzip.open(diff_path.with_suffix(".tmp"), "wt", encoding="utf-8") as stream:
        for key, ref in references.items():
            left, right = changes[ref], changes[key]
            tally = Counter()
            outside = Counter()
            suite = arms[key]["suite"]
            test_prefix = "docs/generated/tests/" if suite == "generated" else "tests/"
            for name in sorted(left.keys() | right.keys()):
                a, b = left.get(name), right.get(name)
                if a == b:
                    reason = "identical"
                elif a is None:
                    reason = "candidate_only_change"
                elif b is None:
                    reason = "stock_only_change"
                else:
                    reason = "different"
                tally[reason] += 1
                if not name.startswith(test_prefix):
                    outside[reason] += 1
                if reason == "identical":
                    continue
                stream.write(json.dumps(dict(stock=ref, candidate=key, path=name, stock_change=a,
                                             candidate_change=b, reason=reason)) + "\n")
            counts[key] = dict(stock=ref, runner=arms[key]["name"], counts=tally, outside_selected_test_tree=outside,
                               timestamped_replay_sessions=compare_replays(left, right))
    diff_path.with_suffix(".tmp").replace(diff_path)
    summary = dict(revision=revision, staged_files=len(tracked), arms=len(needed), comparisons=counts)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    write_report(summary, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "repo", "out", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--arm", action="append", help="compare this candidate with its matrix stock reference")
    args = parser.parse_args()
    compare(args.matrix, args.repo, args.out, args.harness, args.arm)
