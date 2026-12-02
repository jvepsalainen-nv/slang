"""Compare native request latency and protocol semantics with polling and blocking wakeup."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import threading
import time

def packet(call):
    body=json.dumps(call).encode()
    return f"Content-Length: {len(body)}\r\n\r\n".encode()+body

def unit(i):
    return dict(jsonrpc="2.0",method="unitTest",id=i,
                params=dict(moduleName="slang-unit-test-tool",testName="utf8Decode",enabledApis=0,enableDebugLayers=False))

def read(stream):
    header=stream.readline()
    if not header.lower().startswith(b"content-length:"):
        raise ValueError(f"native reply header {header[:120]!r}")
    length=int(header.split(b":",1)[1])
    if not 0<=length<=64*1024**2:
        raise ValueError(length)
    while True:
        line=stream.readline()
        if line==b"\r\n":
            break
        if not line:
            raise EOFError("native header ended early")
    body=stream.read(length)
    if len(body)!=length:
        raise EOFError("native reply ended early")
    return json.loads(body)


def run(exe,mode,path,server_args=()):
    path.mkdir(parents=True)
    env=dict(os.environ,SLANG_TEST_SERVER_WAKE_INPUT="1" if mode=="wake" else "0")
    env.pop("SLANG_TEST_SERVER_TRACE_DIR",None)
    samples=[]
    with (path/"stderr.log").open("wb") as error, subprocess.Popen([str(exe),"-parent-pid",str(os.getpid()),*server_args],
            cwd=path,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=error) as proc:
        timer=threading.Timer(30,proc.kill)
        timer.start()
        try:
            def send(payload):
                proc.stdin.write(payload)
                proc.stdin.flush()
            def receive(i):
                reply=read(proc.stdout)
                if reply.get("id")!=i or reply["result"]["returnCode"]!=0:
                    raise ValueError(reply)
                return reply
            send(packet(unit(0)))
            receive(0)
            for i in range(1,61):
                gap=(0,.002,.035)[i%3]
                if gap:
                    time.sleep(gap)
                before=time.perf_counter_ns()
                send(packet(unit(i)))
                receive(i)
                samples.append(dict(gap_ms=gap*1000, elapsed_ms=(time.perf_counter_ns()-before)/1e6))
            pair=packet(unit(100))+packet(unit(101))
            send(pair)
            receive(100)
            receive(101)
            fragmented=packet(unit(102))
            for piece in (fragmented[:5],fragmented[5:28],fragmented[28:]):
                send(piece)
                time.sleep(.005)
            receive(102)
            send(packet(dict(jsonrpc="2.0",method="unknownMethod",id=103,params={})))
            invalid=read(proc.stdout)
            assert invalid.get("id")==103 and "error" in invalid,invalid
            send(packet(unit(104)))
            proc.stdin.close()
            final=receive(104)
            rc=proc.wait(timeout=5)
            if rc:
                raise RuntimeError(f"native server exit {rc}")
            return dict(mode=mode,samples=samples,pipelined=2,fragmented=1,final_after_eof=final,
                        invalid_method=invalid["error"]["code"],exit=rc)
        finally:
            timer.cancel()
            if proc.poll() is None:proc.kill()


def truncated(exe, mode, root, server_args=()):
    env=dict(os.environ,SLANG_TEST_SERVER_WAKE_INPUT="1" if mode=="wake" else "0")
    env.pop("SLANG_TEST_SERVER_TRACE_DIR",None)
    p=subprocess.run([exe,"-parent-pid",str(os.getpid()),*server_args],cwd=root,env=env,
                     input=b"Content-Length: 250\r\n\r\n{",capture_output=True,timeout=5)
    return dict(exit=p.returncode,stdout_bytes=len(p.stdout),stderr=p.stderr.decode(errors="replace"))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("stock","instrumented","out","harness"):
        p.add_argument(name,type=lambda s:Path(s).resolve())
    p.add_argument("--blocking-stdin",action="store_true",help="Exercise the prototype launch option")
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from four_core_trial import performance_cores
    import ctypes
    from ctypes import wintypes
    cpus=performance_cores(8)[1]
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    if not k.SetProcessAffinityMask(wintypes.HANDLE(-1),ctypes.c_size_t(sum(1<<c for c in cpus))):
        raise ctypes.WinError(ctypes.get_last_error())
    rows=[]
    with local_experiment():
        for rep in range(3):
            modes=["stock","poll","wake"]
            for mode in modes[rep:]+modes[:rep]:
                exe=args.stock if mode=="stock" else args.instrumented
                dest=args.out/f"{rep}-{mode}"
                server_args = ["-blocking-stdin"] if args.blocking_stdin and mode=="wake" else []
                row=run(exe,mode,dest,server_args)
                row["truncated"]=truncated(exe,mode,dest,server_args)
                assert not row["truncated"]["stdout_bytes"] and "read state is Error" in row["truncated"]["stderr"]
                rows.append(row)
                (args.out/"observations.json").write_text(json.dumps(rows,indent=2))
    summary={}
    for mode in ("stock","poll","wake"):
        summary[mode]={}
        for gap in (0,2,35):
            times=sorted(s["elapsed_ms"] for r in rows if r["mode"]==mode for s in r["samples"] if s["gap_ms"]==gap)
            summary[mode][gap]=dict(n=len(times),median_ms=statistics.median(times),p95_ms=times[round((len(times)-1)*.95)])
    (args.out/"summary.json").write_text(json.dumps(summary,indent=2))
    print(summary)
