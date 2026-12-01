"""Package portable local trial evidence and identify all inputs and outputs by SHA-256."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def bundle(dest, files, base):
    dest.parent.mkdir(parents=True, exist_ok=True)
    records = []
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(files):
            name = path.relative_to(base).as_posix()
            entry = zipfile.ZipInfo(name, date_time=(1980,1,1,0,0,0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            with path.open("rb") as source, archive.open(entry,"w") as target:
                shutil.copyfileobj(source,target)
            records.append(dict(path=name, bytes=path.stat().st_size, sha256=digest(path)))
        contents = zipfile.ZipInfo("contents.json", date_time=(1980,1,1,0,0,0))
        contents.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(contents, json.dumps(records, indent=2))
    return dict(bundle=dest.name, files=len(records), bytes=dest.stat().st_size, sha256=digest(dest))


def controls(root, dest):
    for platform in ("windows", "linux"):
        directory = root / ("candidate-faults-" + platform)
        rows = json.loads((directory / "summary.json").read_text())
        assert len(rows) == 54 and not any(r["errors"] or r["survivors"] for r in rows)
        files = [p for p in directory.rglob("*") if p.is_file() and p.suffix in (".json", ".jsonl", ".log", ".txt")]
        bundle(dest / f"faults-{platform}.zip", files, directory)
    for name in ("faults-windows-1", "faults-windows-fixed"):
        directory = root / name
        files = [directory / "summary.json", *[p for p in directory.glob("*/17-orphan/*") if p.is_file()]]
        bundle(dest / (name + ".zip"), files, directory)


def shutdown_controls(root, dest):
    index = []
    for name in ("shutdown-probes-frozen", "v2-faults-windows", "v2-faults-linux", "v2-faults-linux-fixed"):
        directory = root / name
        rows = json.loads((directory / "summary.json").read_text())
        if name != "shutdown-probes-frozen":
            assert len(rows) == 63 and not any(r["survivors"] for r in rows)
            failures = sum(bool(r["errors"]) for r in rows)
            assert failures == (25 if name == "v2-faults-linux" else 0)
        files = [p for p in directory.rglob("*") if p.is_file() and p.suffix in (".json",".jsonl",".log",".txt")]
        index.append(bundle(dest / (name + ".zip"), files, directory))
        shutil.copyfile(directory / "summary.json", dest / (name+".json"))
    (dest / "index.json").write_text(json.dumps(index, indent=2))


def final_controls(root, dest):
    index = []
    for system in ("windows", "linux"):
        directory = root / ("v3-faults-" + system)
        rows = json.loads((directory / "summary.json").read_text())
        if len(rows) != 69 or any(r["errors"] or r["survivors"] for r in rows):
            raise ValueError(f"Incomplete final supervision controls for {system}")
        files = [p for p in directory.rglob("*") if p.is_file() and p.suffix in (".json",".jsonl",".log",".txt")]
        index.append(bundle(dest / (system + ".zip"), files, directory))
        shutil.copyfile(directory / "summary.json", dest / (system+".json"))
    (dest / "index.json").write_text(json.dumps(index, indent=2))


def arms(root, dest):
    matrix = root / "paired"
    manifest = json.loads((matrix / "matrix.json").read_text())
    index = []
    for arm in manifest["arms"]:
        directory = matrix / arm["key"]
        if not (directory / "run.json").exists():
            raise ValueError(f"Incomplete matrix arm {directory.name}")
        representative = (arm["suite"] in ("default", "generated") and arm["rep"] == 1
                          and "-r1-" in directory.name)
        # All arms retain native logs, attempts, outcomes, protocols and CPU snapshots.
        # Full event streams are large. Publish representative 8-slot streams and a digest
        # of every other stream so that local raw evidence can be checked.
        files = []
        raw = {}
        for path in directory.iterdir():
            if not path.is_file():
                continue
            if path.name in ("events.jsonl", "rust-events.jsonl"):
                raw[path.name] = digest(path)
                if (representative and arm["slots"] == 8) or arm["name"] == "rust":
                    files.append(path)
            elif path.name not in ("history.json", "run.activity-live.jsonl"):
                files.append(path)
        entry = bundle(dest / (directory.name + ".zip"), files, directory)
        entry.update(arm=arm, event_sha256=raw)
        index.append(entry)
    for suite in ("default", "generated"):
        path = root / f"resources-{suite}-8/history.json"
        assert digest(path) == manifest["histories"][suite]
        (dest / (suite + "-history.json.gz")).write_bytes(gzip.compress(path.read_bytes(),mtime=0))
    shutil.copyfile(matrix / "matrix.json", dest / "matrix.json")
    (dest / "index.json").write_text(json.dumps(index, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("controls", "shutdown", "final-controls", "arms"))
    for name in ("root", "dest", "harness"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    args = p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        {"controls": controls, "shutdown": shutdown_controls, "final-controls": final_controls, "arms": arms}[args.mode](args.root, args.dest)
