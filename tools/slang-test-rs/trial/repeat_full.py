"""Repeat the selected full Windows suite in five predeclared, counterbalanced rounds."""
import json
from pathlib import Path
import subprocess
import sys


def run(root, source, native_bin, candidate, suite):
    orders = ["ABC", "CBA", "BCA", "ACB", "CAB"]
    workers = 8
    corpus = "unfiltered Windows default and both unit registries"
    if suite == "docs":
        workers = 4
        corpus = "complete generated Windows suite and both unit registries"
        orders = ["BAC","CBA","ACB","BCA","CAB"]
    protocol = dict(orders=orders, workers=workers, gpu_workers=workers, recycle_after=128,
                    candidate=str(candidate), native_bin=str(native_bin), source=str(source),
                    suite=corpus, outer_retries="normal Release",
                    cache="warm OS caches, independent fixture and new workers per arm",
                    interpretation="Current-runner timings. A missing case or different verdict fails the adoption gate.")
    target=root/f"{suite}-repeat-protocol.json"
    if target.exists() and json.loads(target.read_text()) != protocol:
        raise ValueError("Existing protocol differs")
    target.write_text(json.dumps(protocol,indent=2))
    for i, order in enumerate(orders,1):
        destination=root/f"repeat-windows-{suite}-{i}"
        if all((destination/f"parity-{arm}.json").is_file() for arm in "BC"):
            continue
        subprocess.run([sys.executable,str(Path(__file__).with_name("local_suite.py")),str(source),str(native_bin),
                        str(candidate),str(destination),"--suite","default" if suite=="full" else "docs","--gpu-workers",str(workers),"--order",order], check=True)


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser()
    for arg in ("root","source","native_bin","candidate"):
        parser.add_argument(arg,type=lambda s:Path(s).resolve())
    parser.add_argument("--suite",choices=["full","docs"],default="full")
    args = parser.parse_args()
    run(args.root,args.source,args.native_bin,args.candidate,args.suite)
