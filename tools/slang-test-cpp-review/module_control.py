"""Re-read distinct retained module bytes with the frozen native compiler and compare dumps."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", required=True, help="Common fixture-relative module name")
    for option in ("compiler","harness","out"):
        parser.add_argument("--"+option,type=lambda p:Path(p).resolve(),required=True)
    parser.add_argument("arms",nargs="+",type=lambda p:Path(p).resolve())
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    data={}
    with local_experiment():
        rows=[]
        for i,arm in enumerate(args.arms):
            fixture=Path(json.loads((arm/"protocol.json").read_text())["fixture"])
            blob=(fixture/args.path).read_bytes()
            # Use identical arguments from a single clean working directory. Replacing only
            # this diagnostic copy removes arm-specific path spellings from the dump.
            module=args.out/"input.slang-module"
            module.write_bytes(blob)
            proc=subprocess.run([str(args.compiler),"-dump-module",module.name],cwd=args.out,
                                capture_output=True,timeout=60)
            assert proc.returncode==0 and (proc.stdout or proc.stderr), (arm,proc.returncode,proc.stderr)
            for ext,output in (("stdout",proc.stdout),("stderr",proc.stderr)):
                (args.out/(str(i)+"."+ext)).write_bytes(output)
            rows.append(dict(arm=arm.name,module_sha256=hashlib.sha256(blob).hexdigest(),
                             stdout_sha256=hashlib.sha256(proc.stdout).hexdigest(),stderr_sha256=hashlib.sha256(proc.stderr).hexdigest(),
                             exit=proc.returncode,size=len(blob),stdout_bytes=len(proc.stdout),stderr_bytes=len(proc.stderr)))
            data[arm.name]=blob
        pairs=[]
        for a,b in itertools.combinations(data,2):
            x,y=data[a],data[b]
            different=[i for i in range(min(len(x),len(y))) if x[i]!=y[i]]
            pairs.append(dict(left=a,right=b,byte_differences=len(different)+abs(len(x)-len(y)),
                              sample_offsets=different[:32]))
        (args.out/"summary.json").write_text(json.dumps(dict(path=args.path,arms=rows,pairs=pairs),indent=2))


if __name__=="__main__":
    main()
