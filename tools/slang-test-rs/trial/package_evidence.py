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
    evidence_meta = ("compatibility.md", "retained-outputs.md", "ci-matrix.json", "ci-matrix.jsonl", "pinned-jobs.tsv")
    files.extend(root/name for name in evidence_meta if (root/name).is_file())
    for p in root.iterdir():
        if p.is_file() and p.name in {"decision.md","parallelism.md","scaling-costs.md","scaling-costs.json","runtime-activity.md","runtime-live.md","runtime-activity.json","runtime-activity.png","runtime-activity-relative.png","ellie-comparison.md","matched-limits.md","host.json","local-protocol.txt","repeat-protocol.txt","matched-protocol.txt","protocol.txt","reliability.json","generated-repetitions.json","adapters-windows.log","adapters-linux.log","native-limit-build.log"}:
            files.append(p)
        if p.name=="native-limit-build" and (p/"build-inputs.json").exists():
            files.extend(p/k for k in ("build-inputs.json","CMakeLists.txt","slang-test-main.cpp","native_gpu_limit.h","build.cmd"))
        if p.is_dir() and (p.name.startswith(("local-windows-","local-linux-","repeat-windows-docs-","matched-")) or
                             p.name in {"controls-corrected","controls-frozen","linux-controls-frozen","transport-v4","transport-frozen","linux-transport-frozen","linux-oom-frozen","abort-frozen","local-slice","parallel-full","parallel-scale","ellie-full"}):
            for base,dirs,names in os.walk(p):
                dirs[:]=[d for d in dirs if not d.startswith("fixtures-")]
                for name in names:
                    file=Path(base)/name
                    if file.suffix in {".json",".jsonl",".log",".txt",".tsv",".csv"}:files.append(file)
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
            if p.is_file() and p.suffix in {".py",".rs",".h"}:z.write(p,"reproduction/"+p.name)
        z.writestr("sha256.json",json.dumps(stamps,indent=2))
    with zipfile.ZipFile(destination) as z:
        failed=z.testzip()
        if failed:raise OSError(f"archive verification failed for {failed}")
        print(f"{len(z.namelist())} entries, {destination.stat().st_size} bytes")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);package(p.parse_args().root)
