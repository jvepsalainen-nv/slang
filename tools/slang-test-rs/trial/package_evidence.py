"""Package the frozen local trial measurements without fixture trees, toolchains or executables."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import zipfile
from local_report import render
from reliability import audit

def package(root):
    render(root)
    audit(root)
    files=[]
    for p in root.iterdir():
        if p.is_file() and p.name in {"decision.md","host.json","local-protocol.txt","repeat-protocol.txt","protocol.txt","reliability.json","generated-repetitions.json"}:
            files.append(p)
        if p.is_dir() and (p.name.startswith(("local-windows-","local-linux-","repeat-windows-docs-")) or
                             p.name in {"controls-corrected","controls-frozen","linux-controls-frozen","transport-v4","transport-frozen","linux-transport-frozen","linux-oom-frozen","abort-frozen","local-slice"}):
            for base,dirs,names in os.walk(p):
                dirs[:]=[d for d in dirs if not d.startswith("fixtures-")]
                for name in names:
                    file=Path(base)/name
                    if file.suffix in {".json",".jsonl",".log",".txt"}:files.append(file)
    # Include the branch's exact reproduction scripts in addition to the artifact IDs and binary hashes.
    scripts=Path(__file__).parent
    destination=root/"local-trial-evidence.zip"
    stamps={}
    with zipfile.ZipFile(destination,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for p in sorted(files):
            name=p.relative_to(root).as_posix()
            with p.open("rb") as f:stamps[name]=hashlib.file_digest(f,"sha256").hexdigest()
            z.write(p,name)
        for p in scripts.glob("*"):
            if p.is_file() and p.suffix in {".py",".rs"}:z.write(p,"reproduction/"+p.name)
        z.writestr("sha256.json",json.dumps(stamps,indent=2))
    with zipfile.ZipFile(destination) as z:
        failed=z.testzip()
        if failed:raise OSError(f"archive verification failed for {failed}")
        print(f"{len(z.namelist())} entries, {destination.stat().st_size} bytes")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);package(p.parse_args().root)
