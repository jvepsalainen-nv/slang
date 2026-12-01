"""Verify the consecutive-failure circuit breaker with an outer retry pending for each failure."""
from pathlib import Path
import argparse
import json
import os
import re
import subprocess

def run(a):
    a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=False)
    report={}
    for arm,exe in (("A",a.bin/"slang-test.exe"),("B",a.rust)):
        cwd=a.out/arm;cases=cwd/"cases";cases.mkdir(parents=True)
        for i in range(36):
            (cases/f"{i:02}.slang").write_text("//TEST:SIMPLE(filecheck=CHECK,exit-code=2):-version\n//CHECK: result code =\n")
        events=cwd/"events.jsonl"
        cli=[str(exe.resolve()),"-use-test-server","-server-count","1","-api","none","-test-dir","cases","cases/"]
        if arm=="B":cli+=["--bin-dir",str(a.bin.resolve()),"--events",str(events)]
        out=subprocess.run(cli,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=150)
        (cwd/"log.txt").write_bytes(out.stdout);log=out.stdout.decode(errors="replace")
        if arm=="A":
            pending=re.findall(r"^failed\(pending retry\) '([^']+)'",log,re.M)
            failed=re.findall(r"^FAILED test: '([^']+)'",log,re.M)
            succeeded=out.returncode!=0 and len(set(failed))==32 and set(pending)==set(failed) and "Stopped scheduling" in log
            info=dict(pending=len(pending),charged=len(failed),never_started=36-len(set(failed)))
        else:
            es=[json.loads(l)for l in events.read_text().splitlines()]
            final=[i for i in es if i["event"]=="final"];attempts=[i for i in es if i["event"]=="attempt"]
            charged=[i for i in final if i["status"]=="failed"]
            cancelled=[i for i in final if i["status"]=="aborted"]
            succeeded=out.returncode!=0 and len({i["case"] for i in final})==len(final)==36 and len(charged)==32 and len(cancelled)==4 and len(attempts)==32
            info=dict(attempts=len(attempts),charged=len(charged),explicitly_aborted=len(cancelled))
        report[arm]=dict(passed=succeeded,exit=out.returncode,**info)
    (a.out/"summary.json").write_text(json.dumps(report,indent=2))
    print(report)
    return int(any(not row['passed'] for row in report.values()))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("bin","rust","out"):p.add_argument(arg,type=Path)
    from host_lock import local_experiment
    with local_experiment():
        raise SystemExit(run(p.parse_args()))
