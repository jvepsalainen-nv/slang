"""Extract resolved commands and reported case IDs from the pinned GitHub Actions run log ZIP."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shlex
import zipfile

def extract(archive, jobs, out):
    lanes={}
    with jobs.open(encoding="utf-8-sig") as file:
        metadata=[line.rstrip("\n").split("\t") for line in file]
    with zipfile.ZipFile(archive) as z, out.with_suffix(".jsonl").open("w",encoding="utf-8") as ledger:
        union=set()
        for job,name,conclusion,runner,labels in metadata:
            if not name.endswith("/ test-slang"): continue
            lane=name.split(" / ")[0]
            key=next((k for k in z.namelist() if "/" not in k and k.endswith(lane+" _ test-slang.txt")),None)
            if not key: continue
            data=z.read(key).decode("utf-8-sig",errors="replace")
            info=dict(job_id=job,github_conclusion=conclusion,runner=runner,labels=labels,commands=[],probes=[],summaries=[])
            counts=Counter()
            for line in data.splitlines():
                line=re.sub(r"^\S+Z\s+","",line)
                if line.startswith("+ ") and re.search(r"[/\\]slang-test(?:\.exe)?\s",line):
                    cmd=line[2:].strip()
                    try: argv=shlex.split(cmd)
                    except ValueError: argv=None
                    info["commands"].append(dict(raw=cmd,argv=argv))
                if line.startswith(("Supported backends:","Check ","Adapter:")):
                    info["probes"].append(line)
                if "% of tests passed (" in line and not "echo " in line:info["summaries"].append(line)
                m=re.match(r"^(passed|FAILED|failed\(expected\)|ignored) test: '(.+?)'",line)
                if m:
                    cid=m[2].replace("\\","/")
                    union.add(cid)
                    counts[m[1]]+=1
                    ledger.write(json.dumps(dict(lane=lane,invocation=len(info["commands"]),case=cid,status=m[1]))+"\n")
            info["reported_verdicts"]=dict(counts)
            lanes[lane]=info
    out.with_suffix(".json").write_text(json.dumps(dict(lanes=lanes,union_reported_ids=len(union),
        sum_reported_verdicts=sum(sum(i["reported_verdicts"].values()) for i in lanes.values())),indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("archive","jobs","out"):p.add_argument(arg,type=Path)
    a=p.parse_args();extract(a.archive,a.jobs,a.out)
