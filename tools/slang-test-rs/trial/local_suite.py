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
import time
from datetime import datetime, timezone
from compare import compare
from host_lock import local_experiment
from stage import stage

def main():
    p=argparse.ArgumentParser()
    for arg in ("source","native","rust","out"):p.add_argument(arg,type=Path)
    p.add_argument("--suite",choices=["default","docs","cpu"],required=True)
    p.add_argument("--order",choices=["ABC","BCA","CAB","BAC","ACB","CBA","AB","BA"],default="ABC")
    p.add_argument("--fixture-tar",type=Path,help="optional git archive of the exact source revision")
    p.add_argument("--user",help="unprivileged Linux user for a root-owned cgroup supervisor")
    p.add_argument("--scratch",type=Path,help="optional root for new per-arm fixture directories")
    p.add_argument("--gpu-workers",type=int,help="GPU limit for C. Defaults to the total worker count for matched parallelism.")
    p.add_argument("--first-run",action="store_true",help="Give each runner empty private temp, CUDA, GL and XDG cache directories.")
    args=p.parse_args()
    queued=time.monotonic()
    with local_experiment():
        run(args,time.monotonic()-queued if os.name=="nt" else None)


def run(args,queue_s):
    args.out=args.out.resolve();args.source=args.source.resolve();args.native=args.native.resolve();args.rust=args.rust.resolve()
    args.out.mkdir(parents=True,exist_ok=False)
    if args.user:
        import pwd
        user=pwd.getpwnam(args.user)
        os.chown(args.out,user.pw_uid,user.pw_gid)
    workers=4 if args.suite=="docs" else 8
    gpu_limit=workers if args.gpu_workers is None else args.gpu_workers
    if not 1<=gpu_limit<=workers:raise ValueError("--gpu-workers must be in [1, total workers]")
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
    if args.first_run:
        meta["cache"]="first process launch on fresh fixtures; isolated empty temp and named shader cache directories; OS page cache and other driver caches uncontrolled"
    (args.out/"inputs.json").write_text(json.dumps(meta,indent=2))
    scratch=(args.scratch.resolve()/args.out.name) if args.scratch else args.out
    timings=dict(windows_lock_wait_s=queue_s,arms={})
    for arm in args.order:
        staging_start=time.monotonic()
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
        env=os.environ.copy()
        if args.first_run:
            cache=scratch/("cache-"+arm)
            private={}
            for name,variables in (("temp",("TMP","TEMP","TMPDIR")),("cuda",("CUDA_CACHE_PATH",)),
                                   ("gl",("__GL_SHADER_DISK_CACHE_PATH",)),("xdg",("XDG_CACHE_HOME",))):
                directory=cache/name
                directory.mkdir(parents=True,exist_ok=False)
                if args.user:os.chown(directory,user.pw_uid,user.pw_gid)
                assert not any(directory.iterdir())
                for variable in variables:private[variable]=str(directory)
            env.update(private)
            config=dict(environment=private,initial_files=0)
            cache_record=args.out/(arm+"-first-run.json")
            cache_record.write_text(json.dumps(config,indent=2))
        timing=dict(fixture_and_environment_s=time.monotonic()-staging_start,
                    supervisor_start_utc=datetime.now(timezone.utc).isoformat())
        ret=subprocess.run([*supervisor,str(cwd),str(args.out/arm),str(exe),*cli],env=env).returncode
        timing["supervisor_exit_utc"]=datetime.now(timezone.utc).isoformat()
        timings["arms"][arm]=timing
        (args.out/"staging-times.json").write_text(json.dumps(timings,indent=2))
        if not (args.out/(arm+".json")).is_file():raise RuntimeError(f"{arm} supervisor failed ({ret})")
        if args.first_run:
            config["retained_files"]={d.name:sum(f.is_file() for f in d.rglob("*")) for d in cache.iterdir()}
            cache_record.write_text(json.dumps(config,indent=2))
        for candidate in "BC":
            if (args.out/"A.json").exists() and (args.out/(candidate+".json")).exists():
                compare(args.out/"A.log",args.out/(candidate+"-events.jsonl"),args.out/("parity-"+candidate))
if __name__=="__main__":
    main()
