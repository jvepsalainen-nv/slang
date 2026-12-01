"""Repeat the full Windows default suite in five predeclared, counterbalanced rounds."""
import json
from pathlib import Path
import subprocess
import sys


def run(root, source, native_bin, candidate):
    orders = ["ABC", "CBA", "BCA", "ACB", "CAB"]
    protocol = dict(orders=orders, workers=8, gpu_workers=8, recycle_after=128,
                    candidate=str(candidate), native_bin=str(native_bin), source=str(source),
                    suite="unfiltered Windows default and both unit registries", outer_retries="normal Release",
                    cache="warm OS caches, independent fixture and new workers per arm",
                    interpretation="Current-runner timings. A missing case or different verdict fails the adoption gate.")
    target=root/"full-repeat-protocol.json"
    if target.exists() and json.loads(target.read_text()) != protocol:
        raise ValueError("Existing protocol differs")
    target.write_text(json.dumps(protocol,indent=2))
    for i, order in enumerate(orders,1):
        destination=root/f"repeat-windows-full-{i}"
        if all((destination/f"parity-{arm}.json").is_file() for arm in "BC"):
            continue
        subprocess.run([sys.executable,str(Path(__file__).with_name("local_suite.py")),str(source),str(native_bin),
                        str(candidate),str(destination),"--suite","default","--gpu-workers","8","--order",order], check=True)


if __name__=="__main__":
    run(*(Path(s).resolve() for s in sys.argv[1:]))
