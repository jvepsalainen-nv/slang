"""Kill an owned synthetic worker through a real cgroup-v2 memory limit and inspect the Rust ledger."""
import argparse
import json
import os
from pathlib import Path
import pwd
import subprocess
import time
import uuid

def main():
    p=argparse.ArgumentParser()
    for arg in ("rust","bin","worker","out"):p.add_argument(arg,type=Path)
    p.add_argument("--user",required=True)
    a=p.parse_args()
    a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=False)
    user=pwd.getpwnam(a.user)
    cases=a.out/"cases";cases.mkdir()
    (cases/"input.slang").write_text("//TEST:SIMPLE:\n")
    os.chown(a.out,user.pw_uid,user.pw_gid)
    cg=Path("/sys/fs/cgroup")/("slang-oom-control-"+uuid.uuid4().hex)
    cg.mkdir()
    try:
        (cg/"memory.max").write_text("100663296")
        (cg/"memory.swap.max").write_text("0")
        events=a.out/"events.jsonl";pidfile=a.out/"pid"
        cmd=[str(a.rust),"--bin-dir",str(a.bin),"--trial-worker",str(a.worker.resolve()),"--events",str(events),
            "-api","none","-disable-retries","--timeout-seconds","12","-test-dir","cases","cases/"]
        env=dict(os.environ,SLANG_TRIAL_FAULT="oom",SLANG_TRIAL_PID=str(pidfile),SLANG_TRIAL_MEMORY_CGROUP=str(cg),HOME=user.pw_dir)
        with (a.out/"log.txt").open("wb") as stream:
            proc=subprocess.Popen(cmd,cwd=a.out,env=env,stdout=stream,stderr=subprocess.STDOUT,user=user.pw_uid,group=user.pw_gid)
            attached=[]
            while proc.poll() is None:
                if pidfile.exists():
                    value=pidfile.read_text().strip()
                    if value.isdecimal() and int(value) not in attached:
                        pid=int(value)
                        # Verify ownership, exact executable and live coordinator parent before attachment.
                        status=Path(f"/proc/{pid}/status")
                        if status.exists() and Path(f"/proc/{pid}/exe").resolve()==a.worker.resolve() and f"PPid:\t{proc.pid}\n" in status.read_text():
                            (cg/"cgroup.procs").write_text(str(pid));attached.append(pid)
                time.sleep(.02)
        mem={k:int(v) for k,v in (l.split() for l in (cg/"memory.events").read_text().splitlines())}
        ledger=[json.loads(l)for l in events.read_text().splitlines()]
        end=[x for x in ledger if x["event"]=="final"]
        summary=dict(exit=proc.returncode,workers=attached,memory_events=mem,remaining=(cg/"cgroup.procs").read_text().strip(),final=end,
            passed=proc.returncode==1 and len(attached)==2 and mem["oom_kill"]==2 and len(end)==1 and end[0]["status"]=="failed")
        (a.out/"summary.json").write_text(json.dumps(summary,indent=2))
        return int(not summary["passed"])
    finally:
        if (cg/"cgroup.procs").read_text().strip():(cg/"cgroup.kill").write_text("1")
        cg.rmdir()
if __name__=="__main__":raise SystemExit(main())
