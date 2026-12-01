"""Resume the published STI comparison after filtering a confirmed non-test discovery warning."""
import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import time
from activity_report import render as activity
from ellie_report import report
from ellie_trial import events_csv, private_timing_state, reconcile, sha
from host_lock import local_experiment
from parallel_study import measure
from stage import stage


class Watch:
    def __init__(self,stem,events):
        self.stem=stem;self.events=events;self.pos=0;self.logpos=0;self.last=None;self.repeat=0;self.errors=0

    def stop(self,reason):
        p=self.stem.with_suffix(".stop-request.json")
        if not p.exists():p.write_text(json.dumps(dict(reason=reason,benchmark_eligible=False)))

    def __call__(self):
        if self.events.exists():
            with self.events.open("rb") as f:
                f.seek(self.pos)
                for line in f:
                    if not line.endswith(b"\n"):break
                    self.pos+=len(line)
                    r=next(csv.reader([line.decode("utf-8",errors="replace")]))
                    if len(r)!=3:continue
                    if r[1]=="test":self.repeat=0;self.last=None
                    if r[1]=="batch_start" and " files=1 " in r[2]:
                        key=r[2].partition(" items=[")[2]
                        self.repeat=self.repeat+1 if self.last==key else 1;self.last=key
                        if self.repeat>=12:self.stop("12 repeated single-case assignments without a new test verdict: "+key)
        log=self.stem.with_suffix(".log")
        if log.exists():
            with log.open("rb") as f:
                f.seek(self.logpos);msg=f.read().decode(errors="replace").lower();self.logpos=f.tell()
                self.errors+=msg.count("os error 206")+msg.count("filename or extension is too long")
                if self.errors>=4:self.stop("repeated Windows command-line length failures in native batch startup")


def run(a):
    d=a.out.resolve();comp=d/"compatibility"
    while not (d/"S8-cold.json").exists():time.sleep(2)
    with local_experiment():
        rows=json.loads((d/"results.json").read_text())
        ref=json.loads((d/"intervention.json").read_text())
        warning=ref["warning"]
        baseline={}
        with (d/"native-rust-16.jsonl").open(encoding="utf-8") as src:
            for line in src:
                e=json.loads(line)
                if e["native"]:baseline[e["case"]]=e["native"][-1]
        if warning in baseline or warning not in (d/"A16.log").read_text(encoding="utf-8",errors="replace"):
            raise RuntimeError("warning filter did not validate against stock C++")
        pattern="^"+"".join("\\"+c if c in r".^$*+?{}[]\\|()" else c for c in warning)+"$"
        comp.mkdir()
        (comp/"protocol.json").write_text(json.dumps(dict(excluded_discovery_line=warning,regex=pattern,
            matching_native_test_ids=0,source="unchanged upstream published Windows binary",order=["S16-filtered-cold","S8-warm","S16-warm"],
            child_workers=1,retries=0,cache="identical snapshot trained by the filtered 16-worker run"),indent=2))
        with private_timing_state(comp) as state:
            initial=comp/"trained-timings.json"
            storage=state/"timing.json" if state else None
            jobs=[(16,"filtered-cold",None),(8,"warm" if state else "filtered-cold",None)]
            if state:jobs.append((16,"warm",None))
            for w,label,batch in jobs:
                key=f"S{w}-{label}";stem=d/key;events=d/f"{key}-events.csv"
                cwd=d/("fixtures-"+key);stage(a.source,cwd)
                if storage and label.startswith("warm"):
                    if not initial.exists():raise RuntimeError("filtered cold run did not save timings")
                    shutil.copyfile(initial,storage)
                before=sha(storage) if storage and storage.exists() else None
                cmd=[str(a.sti),"--slang-test",str(a.bin/"slang-test.exe"),"-C",str(cwd),"-j",str(w),
                     "--ignore",pattern,"--retries","0","--diff","none","--color","never","--event-log",str(events)]
                if state is None:cmd.append("--no-timing-cache")
                if batch:cmd+=["--batch-size",str(batch)]
                cmd+=["--","-use-test-server","-server-count","1"]
                metric,_=measure(cwd,stem,cmd,observe=Watch(stem,events))
                after=sha(storage) if storage and storage.exists() else None
                if label=="filtered-cold" and storage and storage.exists():shutil.copyfile(storage,initial)
                raw,kinds,invalid=events_csv(events)
                row=dict(key=key,arm="S",workers=w,metric=metric,cache_before=before,cache_after=after,
                         reported_ids=len(raw),events=kinds,invalid_test_events=len(invalid),warning_filtered=True,
                         batch_override=batch)
                rows.append(row);reconcile(d,rows)
                temp=d/"results.tmp";temp.write_text(json.dumps(rows,indent=2));temp.replace(d/"results.json")
                activity(d.parent);report(d.parent)
                log=stem.with_suffix(".log").read_text(encoding="utf-8",errors="replace").lower()
                if not batch and label=="warm" and ("os error 206" in log or "filename or extension is too long" in log):
                    # Windows limits a CreateProcess command line to 32,767 UTF-16 code units.
                    longest=max(len(case.encode("utf-16le"))//2+3 for case in baseline)
                    limit=max(1,(32767-2048)//longest)
                    jobs.append((w,"warm-argv-capped",limit))
        (d/"compatibility-complete.json").write_text(json.dumps(dict(cases_excluded=0,finished=True)))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("source","bin","sti","out"):p.add_argument(arg,type=Path)
    a=p.parse_args()
    for arg in ("source","bin","sti","out"):setattr(a,arg,getattr(a,arg).resolve())
    run(a)
