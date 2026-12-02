"""Capture the stock server's raw stdout after one native unit reply and orderly quit."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from pipe_control import packet, read, unit


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("server","source","harness","out"):
        parser.add_argument("--"+name,type=lambda s:Path(s).resolve(),required=True)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from stage import stage
    with local_experiment():
        fixture=Path(tempfile.mkdtemp(prefix="slang-raw-server-"))/"suite"
        stage(args.source,fixture)
        rows=[]
        for name in ("utf8Decode","ValidateWithDownstreamCompiler","obfuscationWithSeparateDebug"):
            request=unit(1)
            request["params"]["testName"]=name
            quit_packet=packet(dict(jsonrpc="2.0",method="quit",id=2,params={}))
            process=subprocess.run([args.server,"-parent-pid",str(os.getpid())],cwd=fixture,
                input=packet(request)+quit_packet,capture_output=True,timeout=60)
            (args.out/(name+".stdout")).write_bytes(process.stdout)
            (args.out/(name+".stderr")).write_bytes(process.stderr)
            offset=process.stdout.find(b"Content-Length:")
            if offset < 0:
                raise ValueError(f"No native reply header for {name}")
            prefix=process.stdout[:offset]
            stream=io.BytesIO(process.stdout[offset:])
            result=read(stream)
            tail=stream.read()
            rows.append(dict(unit=name,server_exit=process.returncode,reply=result,prefix_bytes=len(prefix),tail_bytes=len(tail),extra_bytes=len(prefix)+len(tail),
                             extra_sha256=hashlib.sha256(prefix+tail).hexdigest(),
                             excerpt=(prefix+tail)[:256].decode("utf-8",errors="replace")))
        (args.out/"summary.json").write_text(json.dumps(rows,indent=2))
        if rows[0]["extra_bytes"] or not all(r["reply"]["id"]==1 for r in rows):
            raise ValueError("Invalid native wire control")
        print([(r["unit"],r["extra_bytes"]) for r in rows])


if __name__=="__main__":
    main()
