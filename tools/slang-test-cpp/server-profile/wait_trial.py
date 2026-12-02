"""Run matched full generated suites with native input waits and external resource counters."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source","harness","sdk","history","out"):
        parser.add_argument("--"+name, required=True,type=lambda s:Path(s).resolve())
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(here.parent),str(args.harness)]
    from host_lock import local_experiment
    from measure import run_arm
    for slots,mode in ((4,"poll"),(8,"wake"),(8,"poll"),(4,"wake")):
        arm = args.out/f"{slots}-{mode}"
        with local_experiment():
            for sub in ("requests","waits"):
                (arm/sub).mkdir(parents=True,exist_ok=False)
            cli = ["--source",str(args.source),"--harness",str(args.harness),"--bin",str(args.sdk),
                   "--runner",str(args.sdk/"slang-test-cpp.exe"),"--workers",str(slots),"--physical-cores","8",
                   "--suite","generated","--order","history","--history",str(args.history),"--out",str(arm/"run")]
            env = dict(SLANG_TEST_SERVER_TRACE_DIR=str(arm/"requests"),SLANG_TEST_INPUT_WAIT_DIR=str(arm/"waits"),
                       SLANG_TEST_SERVER_WAKE_INPUT=str(int(mode=="wake")))
            print("Starting",arm.name,flush=True)
            with subprocess.Popen([sys.executable,"-B",str(here/"wait_sampler.py"),str(os.getpid()),
                                   str(arm/"resources.jsonl"),str(arm/"sampler-stop"),str(args.harness)]) as sampler:
                try:
                    run_arm(cli,env)
                finally:
                    (arm/"sampler-stop").touch()
                    if sampler.wait(timeout=30):
                        raise RuntimeError("Resource sampler failed")


if __name__ == "__main__":
    main()
