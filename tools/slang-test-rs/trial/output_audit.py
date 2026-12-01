"""Compare retained fixture outputs of completed, paired 16-worker Windows runs."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess

from host_lock import local_experiment


def tracked_blobs(repo, revision, subtree):
    result = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-r", "-z", revision, "--", subtree])
    blobs = {}
    for entry in result.split(b"\0"):
        if entry:
            header, name = entry.split(b"\t", 1)
            mode, kind, blob = header.split()
            if kind == b"blob":
                blobs[name.decode("utf-8")] = blob.decode("ascii")
    return blobs


def retained_files(fixture, subtree, tracked):
    changes = {}
    present = set()
    for base, directories, filenames in os.walk(fixture / subtree):
        directories[:] = [d for d in directories if not (Path(base) / d).is_junction()]
        for name in filenames:
            p = Path(base) / name
            key = p.relative_to(fixture).as_posix()
            present.add(key)
            size = p.stat().st_size
            git_hash = hashlib.sha1(f"blob {size}\0".encode("ascii"))
            with p.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    git_hash.update(chunk)
            digest = git_hash.hexdigest()
            if digest != tracked.get(key):
                changes[key] = {"change": "modified" if key in tracked else "created",
                                "git_blob": digest, "bytes": size}
    for key in tracked.keys() - present:
        changes[key] = {"change": "absent", "git_blob": None}
    return changes


def normalized(path, fixture):
    content = path.read_bytes()
    if b"\0" in content:
        return None
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text.replace(str(fixture), "<FIXTURE>").replace(fixture.as_posix(), "<FIXTURE>").replace("\r\n", "\n")


def audit(root, repo):
    lines = ["# Retained output files after full-suite runs", "",
             "The audit compares each fixture with its pinned Git tree and then compares the two arms. The default and generated measurements used 16 workers and normal Release retries. Counts include newly created files and modifications or removals of tracked files under the selected test directory. Unchanged tracked references are excluded. The ledger contains each relative path, change type, byte size and Git blob ID. The comparison covers retained artifacts. It cannot observe an in-memory result, a file overwritten by a later target, or a temporary output outside the fixture directory.", "",
             "| Suite | C++ only | Rust only | Same change and bytes | Equivalent text | Different |",
             "|---|---:|---:|---:|---:|---:|"]
    for folder, subtree in [("matched-full", "tests"), ("matched-docs", "docs/generated/tests")]:
        directory = root / folder
        revision = json.loads((directory / "protocol.json").read_text())["fixture_revision"]
        fixtures = [directory / ("fixtures-1-" + key) for key in ("A16", "B16")]
        if not all((directory / (f"1-{arm}16.json")).is_file() for arm in "AB"):
            raise ValueError(f"{folder} has no completed pair")
        tracked = tracked_blobs(repo, revision, subtree)
        native, rust = [retained_files(f, subtree, tracked) for f in fixtures]
        counts = Counter()
        examples = {}
        ledger = directory / "retained-outputs.jsonl"
        with ledger.open("w", encoding="utf-8") as out:
            for name in sorted(native.keys() | rust.keys()):
                a, b = native.get(name), rust.get(name)
                if a is None:
                    result = "Rust only"
                elif b is None:
                    result = "C++ only"
                elif a == b:
                    result = "same"
                else:
                    result = "different"
                    if a["change"] == b["change"] and max(a.get("bytes", 0), b.get("bytes", 0)) <= 16 * 1024 * 1024:
                        left = normalized(fixtures[0] / name, fixtures[0])
                        if left is not None and left == normalized(fixtures[1] / name, fixtures[1]):
                            result = "equivalent text"
                counts[result] += 1
                examples.setdefault(result, name)
                out.write(json.dumps(dict(path=name, native=a, rust=b, status=result)) + "\n")
        lines.append(f"| {folder} | {counts['C++ only']} | {counts['Rust only']} | {counts['same']} | {counts['equivalent text']} | {counts['different']} |")
        (directory / "retained-output-summary.json").write_text(json.dumps(
            dict(revision=revision, subtree=subtree, tracked=len(tracked), native=len(native), rust=len(rust),
                 counts=counts, example_by_status=examples), indent=2))
    lines += ["", "Equivalent text allows CRLF/LF differences and substitutes each runner’s own absolute fixture path. Binary data and files larger than 16 MiB use raw comparison. Differences may be failure transcripts, debug aids, nondeterministic binary data or required test outputs. The ledger records observations without assigning a semantic cause.",
              "", "[Default-tree path ledger](matched-full/retained-outputs.jsonl) · [Generated-tree path ledger](matched-docs/retained-outputs.jsonl)"]
    (root / "retained-outputs.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    import sys
    with local_experiment():
        audit(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
