"""Exercise worker startup, framing, hanging descendants and coordinator cancellation in isolated fixtures."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess
import time

def live(pid):
    if os.name=="nt":
        k=ctypes.WinDLL("kernel32",use_last_error=True)
        k.OpenProcess.restype=ctypes.c_void_p
        h=k.OpenProcess(0x100000,False,pid)
        if not h:return False
        try:return k.WaitForSingleObject(ctypes.c_void_p(h),0)==258
        finally:k.CloseHandle(ctypes.c_void_p(h))
    path=Path(f"/proc/{pid}/stat")
    if path.exists():return path.read_text().split(") ",1)[1][0]!="Z"
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False

def run(a):
    a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=False)
    stub=a.out/("fault-worker.exe" if os.name=="nt" else "fault-worker")
    subprocess.run([a.rustc,Path(__file__).with_name("fault_worker.rs"),"-o",stub],check=True)
    invalid=a.out/"invalid-executable";invalid.write_text("invalid executable\n")
    report={}
    for mode in ["start","wrong-id","truncated","hang","cancel"]:
        cwd=a.out/mode;cases=cwd/"cases";cases.mkdir(parents=True)
        (cases/"input.slang").write_text("//TEST:SIMPLE:\n")
        events=cwd/"events.jsonl";pids=cwd/"owned-pids"
        cmd=[str(a.rust.resolve()),"--bin-dir",str(a.bin.resolve()),"--trial-worker",str(invalid if mode=="start" else stub),
             "--events",str(events),"--timeout-seconds","1","-disable-retries","-api","none","-test-dir","cases","cases/"]
        env=dict(os.environ,SLANG_TRIAL_FAULT=mode,SLANG_TRIAL_PID=str(pids))
        with (cwd/"log.txt").open("wb") as stream:
            p=subprocess.Popen(cmd,cwd=cwd,env=env,stdout=stream,stderr=subprocess.STDOUT)
            if mode=="cancel":
                deadline=time.monotonic()+15
                while not pids.exists() and p.poll() is None and time.monotonic()<deadline:time.sleep(.02)
                if pids.exists():p.kill()
            rc=p.wait(timeout=20)
        es=[json.loads(line) for line in events.read_text().splitlines()]
        ids=[int(x) for x in pids.read_text().split()] if pids.exists() else []
        end=time.monotonic()+2
        while any(live(pid) for pid in ids) and time.monotonic()<end:time.sleep(.05)
        # Reconstruct pending work when the host forcibly cancels the coordinator.
        scheduled={e["case"] for e in es if e["event"]=="manifest"}
        final=[e for e in es if e["event"]=="final"]
        unfinished=sorted(scheduled-{e["case"] for e in final})
        calls=[e for e in es if e["event"] in ("rpc","transport_failure")]
        remain=[pid for pid in ids if live(pid)]
        expected_calls={"start":2,"wrong-id":2,"truncated":2,"hang":1,"cancel":0}[mode]
        ok=rc!=0 and not remain and len(calls)==expected_calls and (len(unfinished)==1 if mode=="cancel" else len(final)==1 and final[0]["status"]=="failed")
        report[mode]=dict(exit_code=rc,owned_pids=ids,remaining=remain,transport_attempts=len(calls),
             expected_attempts=expected_calls,final=final,cancelled=unfinished if mode=="cancel" else [],passed=ok)
        # Clean up only the two disposable processes recorded by the stub in this fresh directory.
        for pid in remain:
            import signal
            os.kill(pid,signal.SIGTERM)
    (a.out/"summary.json").write_text(json.dumps(report,indent=2))
    print({k:v["passed"] for k,v in report.items()})
    return int(any(not item["passed"] for item in report.values()))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("rust","bin","out"):p.add_argument(arg,type=Path)
    p.add_argument("--rustc",default="rustc")
    from host_lock import local_experiment
    with local_experiment():
        raise SystemExit(run(p.parse_args()))
