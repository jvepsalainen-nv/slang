"""Reproduce the local WSL CPU and generated suites with the same frozen Rust sources as Windows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from host_lock import local_experiment

FROZEN = "99cc0732ae2ede7a072a977d3c6aa3ca52d77a5d"
ORDERS = ["BAC", "CBA", "ACB", "BCA", "CAB"]


def mounted(path):
    p = Path(path).resolve()
    return "/mnt/"+p.drive[0].lower()+"/"+p.as_posix().split(":/",1)[1]


def linux_round(args):
    repo, root, source = map(Path,(args.repo,args.evidence,args.source))
    cache = Path(args.linux_area)
    sdk = cache/"sdk"
    native = cache/"native/Release/bin"
    lib = sdk/"usr/lib/x86_64-linux-gnu"
    gcc = sdk/"usr/lib/gcc/x86_64-linux-gnu/15"
    prefix = sdk/"usr/include"
    env = dict(os.environ, PATH=f"{cache}/shims:{sdk}/usr/bin:{native}:"+os.environ["PATH"],
               LIBRARY_PATH=f"{lib}:{gcc}", C_INCLUDE_PATH=f"{prefix}/x86_64-linux-gnu:{prefix}",
               CPLUS_INCLUDE_PATH=f"{prefix}/c++/15:{prefix}/x86_64-linux-gnu/c++/15:{prefix}/x86_64-linux-gnu:{prefix}")
    candidate = cache/"target-99cc0732a/release/slang-test-rs"
    provenance = root/"linux-99cc0732a-build.json"
    if not provenance.is_file():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            snapshot=Path(tmp)
            archive=snapshot/"source.tar"
            # The primary clone and Windows linked worktree share the frozen commit.
            # The primary clone's Git directory is also readable from WSL.
            subprocess.run(["git","-c","safe.directory="+str(source),"-C",str(source),"archive",
                            "--format=tar","-o",str(archive),FROZEN,"--","include","source","tools/slang-test","tools/unit-test",
                            "tools/slang-test-rs/src","tools/slang-test-rs/build.rs","tools/slang-test-rs/Cargo.toml",
                            "tools/slang-test-rs/Cargo.lock"],check=True)
            with tarfile.open(archive) as tar:
                tar.extractall(snapshot,filter="data")
            build_env=dict(env,LD_LIBRARY_PATH=str(lib),CC="gcc",CXX="g++",CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER="gcc",
                           CARGO_TARGET_DIR=str(candidate.parents[1]),CARGO_HOME=str(cache/"cargo"),
                           RUSTFLAGS=f"-C link-arg=-B{lib} -C link-arg=-B{gcc}",
                           SLANG_EXTERNAL_DIR=str(source/"external"))
            with (root/"linux-99cc0732a-build.log").open("wb") as stream:
                subprocess.run(["cargo","build","--offline","--release","--locked","--manifest-path",
                                str(snapshot/"tools/slang-test-rs/Cargo.toml")],env=build_env,cwd=snapshot,
                               stdout=stream,stderr=subprocess.STDOUT,check=True)
        provenance.write_text(json.dumps(dict(source_commit=FROZEN, binary_sha256=hashlib.sha256(candidate.read_bytes()).hexdigest()),indent=2))
    expected=json.loads(provenance.read_text())
    if expected["source_commit"]!=FROZEN or expected["binary_sha256"]!=hashlib.sha256(candidate.read_bytes()).hexdigest():
        raise ValueError("Frozen WSL binary differs from its build record")
    destination=root/("first-run-linux-cpu" if args.first_run else f"repeat-linux-{args.suite}-{args.round}")
    if all((destination/f"parity-{arm}.json").is_file() for arm in "BC"):
        return
    subprocess.run([sys.executable,str(repo/"tools/slang-test-rs/trial/local_suite.py"),str(source),str(native),
                    str(candidate),str(destination),"--suite",args.suite,"--order","BAC" if args.first_run else ORDERS[args.round-1],
                    "--fixture-tar",str(root/"linux-fixtures.tar"),"--user",args.linux_user,
                    "--scratch",str(cache/"repeated-frozen-fixtures"),*(["--first-run"] if args.first_run else [])],env=env,check=True)


def windows(args):
    root = Path(args.evidence)
    protocol = dict(source_commit=FROZEN, rounds=ORDERS, suites={"cpu":8, "docs":4}, workers="A, B and C have the same limits",
                    cache="warm OS caches, fresh fixture and workers", retries="normal Release",
                    execution="each A/B/C round holds the same Windows mutex as the Windows timers; fresh cgroup per command")
    if not args.first_run:
        (root/"linux-repeat-protocol.json").write_text(json.dumps(protocol,indent=2))
    for rep in range(1,2 if args.first_run else 6):
        for suite in (("cpu",) if args.first_run else ("cpu","docs")):
            with local_experiment():
                subprocess.run(["wsl.exe","-d",args.distro,"-u","root","--","python3",mounted(__file__),
                                mounted(args.repo),mounted(args.evidence),mounted(args.source),args.linux_area,args.linux_user,
                                "--suite",suite,"--round",str(rep),*(["--first-run"] if args.first_run else [])],check=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for field in ("repo","evidence","source","linux_area","linux_user"):
        p.add_argument(field)
    p.add_argument("--round",type=int,choices=range(1,6))
    p.add_argument("--suite",choices=["cpu","docs"])
    p.add_argument("--distro",default="Ubuntu")
    p.add_argument("--first-run",action="store_true",help="Run the separate first-launch CPU comparison.")
    args=p.parse_args()
    if os.name=="nt":
        windows(args)
    else:
        linux_round(args)
