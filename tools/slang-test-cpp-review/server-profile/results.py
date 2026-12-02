"""Summarize paired server-receive policy measurements and their native verdict differences."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from analyze import summarize


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def outcomes(directory):
    with (directory/"cases.jsonl").open(encoding="utf-8") as stream:
        return {r["case"]:(r["first"],r["final"],r["final_reports"]) for r in map(json.loads,stream)}


def differences(left, right):
    counts = Counter()
    examples = []
    for case in sorted(left.keys()|right.keys()):
        a, b = left.get(case),right.get(case)
        if a==b:
            continue
        if a is None or b is None:
            counts["selection"]+=1
        else:
            for index,name in enumerate(("first","final","final_reports")):
                counts[name]+=int(a[index]!=b[index])
        examples.append(dict(case=case,left=a,right=b))
    return dict(counts=dict(counts),rows=examples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root","authoritative","out","harness"):
        parser.add_argument("--"+name,type=lambda s:Path(s).resolve(),required=True)
    parser.add_argument("--available",action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        plan = load(args.root/"experiment.json")
        arms, ledgers = {}, {}
        for arm in plan["arms"]:
            key=arm["key"]
            d=args.root/key
            if args.available and not (d/"cases-summary.json").is_file():
                continue
            ledgers[key]=outcomes(d)
            arms[key]=summarize(args.root,key)
            arms[key]["counts"]=load(d/"cases-summary.json")
            run=load(d/"run.json")
            arms[key]["remaining_after_cleanup"]=run["remaining_after_cleanup"]
            arms[key]["mean_cores"]=(run["tree_kernel_cpu_s"]+run["tree_user_cpu_s"])/run["parent_wall_s"]
            reference=args.authoritative/f"{arm['suite']}-8-r1-stock"
            if arm["suite"] in ("default","generated") and (reference/"cases.jsonl").is_file():
                arms[key]["original_stock_difference"]=differences(outcomes(reference),ledgers[key])
        pairs=[]
        for arm in plan["arms"]:
            key=arm["key"]
            if arm["mode"]!="poll" or key not in arms:
                continue
            wake=key.removesuffix("-poll")+"-wake"
            if wake not in arms:
                continue
            pairs.append(dict(poll=key,wake=wake,poll_s=arms[key]["parent_s"],wake_s=arms[wake]["parent_s"],
                              ratio=arms[wake]["parent_s"]/arms[key]["parent_s"],
                              verdict_difference=differences(ledgers[key],ledgers[wake])))
        (args.out/"summary.json").write_text(json.dumps(dict(arms=arms,pairs=pairs),indent=2))
        for p in pairs:
            print(p["poll"],round(p["poll_s"],2),round(p["wake_s"],2),p["verdict_difference"]["counts"])


if __name__=="__main__":
    main()
