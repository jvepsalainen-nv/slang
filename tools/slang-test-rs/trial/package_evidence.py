"""Package the frozen local trial measurements without fixture trees, toolchains or executables."""
import argparse
import hashlib
import io
import json
import os
import subprocess
from tempfile import NamedTemporaryFile
from pathlib import Path
import zipfile
from local_report import render

def package(root,require_complete=False):
    from runtime_phases import render as render_phases
    if (root/"ellie-full"/"B16.json").is_file():
        render_phases(root)
    render(root)
    from audit_local_trial import audit as inspect_evidence
    audit=inspect_evidence(root)
    (root/"local-evidence-audit.json").write_text(json.dumps(audit,indent=2))
    if require_complete and audit["outstanding"]:
        raise RuntimeError("Measurements still outstanding: "+", ".join(audit["outstanding"]))
    files=[]
    evidence_meta = ("compatibility.md", "retained-outputs.md", "ideal-runtime.md", "ideal-runtime.json", "ci-matrix.json", "ci-matrix.jsonl", "pinned-jobs.tsv")
    files.extend(root/name for name in evidence_meta if (root/name).is_file())
    files.extend(root/name for name in ("first-run.md","first-run-protocol.json","worker-memory.md","worker-memory.json",
                                        "candidate-first-failures.md","candidate-first-failures.jsonl") if (root/name).is_file())
    for arm, suffixes in (("A", ("", ".expected.txt", ".vk.actual.txt")), ("B", (".vk.actual",))):
        example = root/"matched-full"/f"fixtures-1-{arm}16"/"tests/render"
        for suffix in suffixes:
            p = example/("update-failure-propagates.slang"+suffix)
            if p.is_file():files.append(p)
    sample_root=root/"matched-full/fixtures-1-B16/tests"
    for stem,suffixes in (("ir/string-literal-hash-reflection",("",".actual")),
                          ("cross-compile/cpp-resource-reflection",("",".32.expected",".64.expected",".actual")),
                          ("bugs/preproc-lex-failure-2",("",".expected",".actual")),
                          ("diagnostics/char-literal-errors-utf8",("",".actual"))):
        for suffix in suffixes:
            p=sample_root/(stem+".slang"+suffix)
            if p.is_file():files.append(p)
    for p in root.iterdir():
        if p.is_file() and p.name in {"decision.md","parallelism.md","scaling-costs.md","scaling-costs.json","runtime-activity.md","runtime-phases.md","runtime-live.md","runtime-activity.json","cpp-rust-runtime.png","ellie-comparison.md","matched-limits.md","host.json","local-protocol.txt","repeat-protocol.txt","matched-protocol.txt","protocol.txt","reliability.json","generated-repetitions.json","local-evidence-audit.json","paired-full-suites.md","paired-full-suites.json","full-repeat-protocol.json","docs-repeat-protocol.json","linux-repeat-protocol.json","linux-99cc0732a-build.json","linux-99cc0732a-build.log","native-limit-rebuild.log","native-limit-allocator-rebuild.log","matched-class-recovery.log","adapters-windows.log","adapters-linux.log","native-limit-build.log"}:
            files.append(p)
        if p.name in {"native-limit-build","native-limit-build-original-calibration"} and (p/"build-inputs.json").exists():
            files.extend(p/k for k in ("build-inputs.json","CMakeLists.txt","slang-test-main.cpp","native_gpu_limit.h","build.cmd"))
        if p.is_dir() and (p.name in {"replay-directory-race","replay-directory-race-first-attempt","startup-scheduling"} or p.name.startswith(("local-windows-","local-linux-","repeat-windows-","repeat-linux-","first-run-","repaired-windows-","matched-")) or
                             p.name in {"controls-corrected","controls-frozen","bounded-worker-faults","linux-controls-frozen","transport-v4","transport-frozen","linux-transport-frozen","linux-oom-frozen","abort-frozen","local-slice","selector-check","candidate-repairs","four-workers","local-mixed-batches","parallel-full","parallel-scale","ellie-full","worker-stdout","natural-worker-faults","schedule-order"}):
            for base,dirs,names in os.walk(p):
                dirs[:]=[d for d in dirs if not d.startswith(("fixtures-","cache-"))]
                for name in names:
                    file=Path(base)/name
                    if file.suffix in {".json",".jsonl",".log",".txt",".tsv",".csv",".md"}:files.append(file)
    # Include the branch's exact reproduction scripts in addition to the artifact IDs and binary hashes.
    scripts=Path(__file__).parent
    destination=root/"local-trial-evidence.zip"
    entries = [(p.relative_to(root).as_posix(), p) for p in files]
    entries.extend(("reproduction/"+p.name, p) for p in scripts.glob("*")
                   if p.is_file() and p.suffix in {".py",".rs",".h"})
    crate = scripts.parent
    source_files = list((crate/"src").rglob("*")) + [crate/n for n in ("build.rs","Cargo.toml","Cargo.lock","README.md")]
    source_files.extend(p for p in (crate/"review").glob("*") if p.suffix in {".md",".png",".json"})
    entries.extend(("tools/slang-test-rs/"+p.relative_to(crate).as_posix(), p) for p in source_files if p.is_file())
    with NamedTemporaryFile(dir=root, suffix=".zip.tmp", delete=False) as temp:
        staging = Path(temp.name)
    try:
        stamps = {}
        with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as z:
            for name, path in sorted(entries):
                if name in stamps:
                    raise ValueError(f"duplicate archive entry {name}")
                digest = hashlib.sha256()
                with path.open("rb") as source, z.open(name, "w", force_zip64=True) as target:
                    while chunk := source.read(1024*1024):
                        digest.update(chunk)
                        target.write(chunk)
                stamps[name] = digest.hexdigest()
            prefix="tools/slang-test-rs/"
            inputs=[prefix+path for path in ("src","Cargo.toml","Cargo.lock","build.rs")]
            revisions = {"frozen-99cc0732a": "99cc0732a"}
            revisions["initial-survey-a35c4d844"]="a35c4d844"
            if (root/"schedule-order/binary-sha256.txt").is_file():
                revisions["schedule-order-54dfe28da"] = "54dfe28da"
            if (root/"candidate-repairs/verified.json").is_file():
                revisions["checker-repairs-b1ff416ec"]="b1ff416ec"
            source_commits={}
            for label,revision in revisions.items():
                source_commits[label]=subprocess.check_output(["git","-C",str(crate.parent.parent),"rev-parse","--verify",revision+"^{commit}"],text=True).strip()
                frozen=subprocess.check_output(["git","-C",str(crate.parent.parent),"archive","--format=zip",revision,"--",*inputs])
                with zipfile.ZipFile(io.BytesIO(frozen)) as snapshot:
                    for file in snapshot.infolist():
                        if file.is_dir():continue
                        name=label+"/"+file.filename
                        content=snapshot.read(file)
                        z.writestr(name,content)
                        stamps[name]=hashlib.sha256(content).hexdigest()
            name="candidate-source-revisions.json"
            content=json.dumps(source_commits,indent=2).encode()
            z.writestr(name,content)
            stamps[name]=hashlib.sha256(content).hexdigest()
            z.writestr("sha256.json", json.dumps(stamps, indent=2))
        with zipfile.ZipFile(staging) as z:
            for name, expected in json.loads(z.read("sha256.json")).items():
                with z.open(name) as member:
                    if hashlib.file_digest(member, "sha256").hexdigest() != expected:
                        raise OSError(f"archive SHA-256 verification failed for {name}")
        staging.replace(destination)
        print(f"{len(stamps)+1} verified entries, {destination.stat().st_size} bytes")
    finally:
        staging.unlink(missing_ok=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path)
    p.add_argument("--require-complete",action="store_true",help="Require all local trial evidence before publishing this archive.")
    args=p.parse_args()
    from host_lock import local_experiment
    with local_experiment():package(args.root,args.require_complete)
