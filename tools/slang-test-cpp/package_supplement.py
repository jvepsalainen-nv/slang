"""Bundle the physical scaling and native server comparisons with logs and raw measurements."""
import argparse
import json
from pathlib import Path
import shutil
import sys
from archive_evidence import bundle

BASE_FILES = ("run.json","run.log","run.activity.json","run.workers.json","protocol.json",
              "cases.jsonl","cases-summary.json","differences.json","differences.jsonl")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind",choices=("physical","server"))
    for name in ("source","out","harness"):
        parser.add_argument(name,type=lambda s:Path(s).resolve())
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        plan=json.loads((args.source/"experiment.json").read_text())
        progress=json.loads((args.source/"progress.json").read_text())
        if args.kind=="server":
            keys=[a["key"] for a in plan["arms"]]
            assert {a["key"] for a in progress}==set(keys)
        else:
            assert len(progress)==len(plan["schedule"])
            keys=[f"{suite}-{cores}-{runner}" for suite,cores in plan["schedule"] for runner in ("stock","prototype")]
        index=[]
        for key in keys:
            directory=args.source/key
            files=[directory/name for name in BASE_FILES if (directory/name).exists()]
            if args.kind=="server":
                files.extend((args.source/"server-events"/key).glob("*.tsv"))
            index.append(bundle(args.out/(key+".zip"),files,args.source))
        for name in ("experiment.json","progress.json"):
            shutil.copyfile(args.source/name,args.out/name)
        (args.out/"index.json").write_text(json.dumps(index,indent=2))


if __name__=="__main__":
    main()
