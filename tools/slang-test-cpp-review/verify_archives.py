"""Verify the published trial ZIP files without running a test or requiring the original workstation."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(review):
    inventory = json.loads((review / "verification/all-archives.json").read_bytes())
    executables = json.loads((review / "executables/sha256.json").read_bytes())
    members = 0
    for name, expected in inventory.items():
        path = review / name
        with path.open("rb") as stream:
            if digest(stream) != expected:
                raise ValueError(f"{name} has a different archive digest")
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if "contents.json" in names:
                rows = json.loads(archive.read("contents.json"))
                declared = {r["path"] for r in rows}
                if (len(rows) != len(declared) or len(names) != len(rows) + 1
                        or declared | {"contents.json"} != set(names)):
                    raise ValueError(f"{name} has a different member list")
                for row in rows:
                    info = archive.getinfo(row["path"])
                    with archive.open(info) as data:
                        if info.file_size != row["bytes"] or digest(data) != row["sha256"]:
                            raise ValueError(f"{name} has a different member {info.filename}")
                members += len(rows)
            else:
                if path.parent != review / "executables" or path.stem not in executables:
                    raise ValueError(f"{name} lacks its contents manifest")
                binary = executables[path.stem]
                if expected != binary["zip_sha256"] or names != [binary["name"]]:
                    raise ValueError(f"{name} differs from its executable manifest")
                with archive.open(binary["name"]) as data:
                    if digest(data) != binary["sha256"]:
                        raise ValueError(f"{name} contains a different executable")
                members += 1
    print(f"Verified {len(inventory)} archives and {members:,} payload files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", nargs="?", type=Path, default=(Path(__file__).resolve().parents[1] / "slang-test-cpp" / "review"))
    verify(parser.parse_args().review.resolve())
