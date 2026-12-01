"""Run a native/Rust pair from independent pinned fixture trees and reconcile its case ledger."""
import argparse
import shutil
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from compare import compare
from stage import stage

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True,help="clean checkout at the fixture revision with populated external/")
    p.add_argument("--bin",type=Path,required=True,help="native Slang artifact bin directory")
    p.add_argument("--rust",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True,help="fresh output directory")
    p.add_argument("--suite",choices=["default","docs"],default="default")
    p.add_argument("--order",choices=["AB","BA"],default="AB")
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--batch-size",type=int,default=0)
    p.add_argument("--gpu-workers",type=int)
    p.add_argument("--user",help="Linux UID name to run as when using a privileged cgroup supervisor")
    p.add_argument("flags",nargs=argparse.REMAINDER)
    args=p.parse_args()
    args.bin=args.bin.resolve();args.rust=args.rust.resolve();args.source=args.source.resolve();args.out=args.out.resolve()
    args.out.mkdir(parents=True,exist_ok=False)
    exe=".exe" if os.name=="nt" else ""
    tools=Path(__file__).parent
    metric="measure_windows.py" if os.name=="nt" else "measure_linux.py"
    if sys.platform=="darwin":raise SystemExit("macOS process-tree footprint sampler is required for a measured run")
    base=["-use-test-server","-server-count",str(args.workers)]
    if args.suite=="docs":base+=["-test-dir","docs/generated/tests","-expected-failure-list","docs/generated/tests/_meta/expected-failures.txt"]
    flags=args.flags[1:] if args.flags[:1]==["--"] else args.flags
    executables={"A":args.bin/("slang-test"+exe),"B":args.rust}
    meta=dict(host=platform.platform(),hostname=platform.node(),source=str(args.source),
        revision=subprocess.check_output(["git","-c","safe.directory="+str(args.source),"rev-parse","HEAD"],cwd=args.source,text=True).strip(),
        suite=args.suite,order=args.order,default_flags=base,extra_flags=flags,
        hashes={str(f):sha(f) for f in [*executables.values(),args.bin/("test-server"+exe),args.bin/("slangc"+exe)]})
    (args.out/"inputs.json").write_text(json.dumps(meta,indent=2))
    if args.user and os.getuid()==0:
        shutil.chown(args.out,user=args.user)
    for arm in args.order:
        cwd=args.out/("fixtures-"+arm);stage(args.source,cwd)
        if args.user and os.getuid()==0:
            import pwd
            uid=pwd.getpwnam(args.user)
            for root,dirs,files in os.walk(cwd):
                for f in [Path(root),*(Path(root)/x for x in files)]:
                    os.chown(f,uid.pw_uid,uid.pw_gid,follow_symlinks=False)
        arm_args=[str(executables[arm]),*base,*flags]
        if arm=="B":
            arm_args+=["--bin-dir",str(args.bin),"--events",str(args.out/"events.jsonl")]
            if args.batch_size:arm_args+=["--batch-size",str(args.batch_size)]
            if args.gpu_workers:arm_args+=["--gpu-workers",str(args.gpu_workers)]
        supervisor=[sys.executable,str(tools/metric)]
        if args.user:supervisor+=["--user",args.user]
        completed=subprocess.run([*supervisor,str(cwd),str(args.out/arm),*arm_args])
        if not (args.out/(arm+".json")).is_file():raise SystemExit(f"measurement failed for {arm}: {completed.returncode}")
    result=compare(args.out/"A.log",args.out/"events.jsonl",args.out/"parity")
    return int(any(result["issues"].values()) or bool(result["discovery_errors"]))
if __name__=="__main__":sys.exit(main())
