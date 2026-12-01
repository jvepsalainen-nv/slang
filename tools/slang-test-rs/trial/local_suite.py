"""Run one full local A/B/C diagnostic round. Use a new destination for every round."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tarfile
from compare import compare
from stage import stage

def main():
    p=argparse.ArgumentParser()
    for arg in ("source","native","rust","out"):p.add_argument(arg,type=Path)
    p.add_argument("--suite",choices=["default","docs","cpu"],required=True)
    p.add_argument("--order",choices=["ABC","BCA","CAB","BAC","ACB","CBA"],default="ABC")
    p.add_argument("--fixture-tar",type=Path,help="optional git archive of the exact source revision")
    p.add_argument("--user",help="unprivileged Linux user for a root-owned cgroup supervisor")
    p.add_argument("--scratch",type=Path,help="optional root for new per-arm fixture directories")
    p.add_argument("--gpu-workers",type=int,help="GPU limit for C. Defaults to the total worker count for matched parallelism.")
    args=p.parse_args()
    args.out=args.out.resolve();args.source=args.source.resolve();args.native=args.native.resolve();args.rust=args.rust.resolve()
    args.out.mkdir(parents=True,exist_ok=False)
    if args.user:
        import pwd
        user=pwd.getpwnam(args.user)
        os.chown(args.out,user.pw_uid,user.pw_gid)
    workers=4 if args.suite=="docs" else 8
    gpu_limit=workers if args.gpu_workers is None else args.gpu_workers
    if not 1<=gpu_limit<=workers:p.error("--gpu-workers must be in [1, total workers]")
    suffix=".exe" if os.name=="nt" else ""
    tools=Path(__file__).parent
    hashes={}
    for name in ["slang-test","test-server","slangc"]:
        path=args.native/(name+suffix)
        with path.open("rb") as f:hashes[str(path)]=hashlib.file_digest(f,"sha256").hexdigest()
    with args.rust.open("rb") as f:hashes[str(args.rust)]=hashlib.file_digest(f,"sha256").hexdigest()
    meta=dict(hashes=hashes,host=platform.node(),os=platform.platform(),order=args.order,
        suite=args.suite,workers=workers,bounded_gpu_limit=gpu_limit,revision=subprocess.check_output(["git","-c","safe.directory="+str(args.source),"-C",str(args.source),"rev-parse","HEAD"],text=True).strip(),
        timeout_ms=os.getenv("SLANG_TEST_RPC_TIMEOUT_MS","120000"),cache="OS warm, fresh fixture and worker tree")
    (args.out/"inputs.json").write_text(json.dumps(meta,indent=2))
    scratch=(args.scratch.resolve()/args.out.name) if args.scratch else args.out
    for arm in args.order:
        cwd=scratch/("fixtures-"+arm)
        if args.fixture_tar:
            cwd.mkdir(parents=True,exist_ok=False)
            with tarfile.open(args.fixture_tar) as archive:archive.extractall(cwd,filter="data")
            (cwd/"external").symlink_to(args.source/"external",target_is_directory=True)
        else:stage(args.source,cwd)
        if args.user:
            for root,dirs,files in os.walk(cwd):
                for f in [Path(root),*(Path(root)/k for k in files)]:os.chown(f,user.pw_uid,user.pw_gid,follow_symlinks=False)
        cli=["-use-test-server","-server-count",str(workers)]
        if args.suite=="docs":cli+=["-test-dir","docs/generated/tests","-expected-failure-list","docs/generated/tests/_meta/expected-failures.txt"]
        if args.suite=="cpu":cli+=["-api","cpu+llvm"]
        if arm=="A":exe=args.native/("slang-test"+suffix)
        else:
            exe=args.rust
            cli+=["--bin-dir",str(args.native),"--events",str(args.out/(arm+"-events.jsonl"))]
            if arm=="C":cli+=["--batch-size","128","--cpu-workers",str(workers),"--gpu-workers",str(gpu_limit)]
        supervisor=[sys.executable,str(tools/("measure_windows.py" if os.name=="nt" else "measure_linux.py"))]
        if args.user:supervisor+=["--user",args.user]
        ret=subprocess.run([*supervisor,str(cwd),str(args.out/arm),str(exe),*cli]).returncode
        if not (args.out/(arm+".json")).is_file():raise RuntimeError(f"{arm} supervisor failed ({ret})")
        for candidate in "BC":
            if (args.out/"A.json").exists() and (args.out/(candidate+".json")).exists():
                compare(args.out/"A.log",args.out/(candidate+"-events.jsonl"),args.out/("parity-"+candidate))
if __name__=="__main__":
    from host_lock import local_experiment
    with local_experiment():main()
