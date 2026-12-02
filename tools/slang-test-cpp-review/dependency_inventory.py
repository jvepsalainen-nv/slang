"""Cross-reference admitted output reservations, source imports and checked module provenance."""
from collections import defaultdict
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

IMPORT = re.compile(rb'^\s*(?:public\s+|export\s+|__exported\s+)?import\s+(?:"([^"\r\n]+)"|([a-zA-Z_][\w.:]*))\s*;', re.M)


def inventory(directory, repo, out):
    protocol = json.loads((directory / "protocol.json").read_text())
    rev = subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    if rev != protocol["revision"]:
        raise ValueError("fixture revision changed")
    owners, produced, verified = defaultdict(set), [], []
    with (directory / "events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            e = json.loads(line)
            if e["event"] == "admitted":
                for path in e["reservations"]:
                    owners[path].add(e["group"])
            if e["event"] == "module_produced":
                produced.append(e)
            elif e["event"] == "module_input_verified":
                assert e["expected_sha1"] == e["observed_sha1"], e
                verified.append(e)
    subtree = "tests" if protocol["suite"] == "default" else "docs/generated/tests"
    blobs = subprocess.check_output(["git","-C",str(repo),"ls-files","-z","--",subtree]).split(b"\0")
    modules = defaultdict(list)
    for path in owners:
        if path.endswith(".slang-module"):
            modules[PurePosixPath(path).stem.lower().replace("-","_")].append(path)
    matches = []
    for raw in blobs:
        if not raw:
            continue
        name = raw.decode("utf-8")
        if not name.endswith((".slang",".slangh")):
            continue
        source = (repo / name).read_bytes()
        for match in IMPORT.finditer(source):
            parsed = (match[1] or match[2]).decode("utf-8",errors="replace")
            spelling = parsed.replace("::","/").replace(".","/")
            key = PurePosixPath(spelling).name.lower().replace("-","_")
            for path in modules.get(key,[]):
                matches.append(dict(source=name,line=source[:match.start()].count(b"\n")+1,spelling=parsed,
                                    possible_module=path,source_also_produces=name in owners[path],
                                    same_directory=PurePosixPath(name).parent==PurePosixPath(path).parent))
    out.parent.mkdir(parents=True, exist_ok=True)
    data = dict(arm=directory.name, fixture_revision=rev, output_owners={k:sorted(v) for k,v in sorted(owners.items())},
                shared_reservations={k:sorted(v) for k,v in owners.items() if len(v)>1},
                possible_source_imports=matches,produced=produced,verified=verified)
    out.write_text(json.dumps(data,indent=2))


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("directory","repo","out","harness"):
        parser.add_argument(name,type=lambda s:Path(s).resolve())
    args=parser.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        inventory(args.directory,args.repo,args.out)
