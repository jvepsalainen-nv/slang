"""Verify the C++ default, a Rust trial invocation and a return to the original C++ binary."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from host_lock import local_experiment
from select_runner import command
from stage import stage


def verify(root, source, native_bin, rust):
    out=root/"selector-check"
    out.mkdir(exist_ok=True)
    args=["-api","cpu+llvm","-use-test-server","-server-count","4","-disable-retries","tests/initializer-list/"]
    selector=Path(__file__).with_name("select_runner.py")
    runs=[]
    outcomes=[]
    with local_experiment():
        attempt = Path(tempfile.mkdtemp(prefix="attempt-",dir=out))
        fixture=root/"fx"/("sel-"+attempt.name.removeprefix("attempt-"))
        stage(source, fixture)
        for i, mode in enumerate((None,"rust","cpp")):
            env=dict(os.environ, SLANG_TEST_BIN=str(native_bin), SLANG_TEST_RUST_EXE=str(rust))
            env.pop("SLANG_TEST_RUNNER",None)
            if mode:env["SLANG_TEST_RUNNER"]=mode
            proc=subprocess.run([sys.executable,str(selector),*args],cwd=fixture,env=env,
                                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
            (attempt/f"{i}.log").write_bytes(proc.stdout)
            results=re.findall(r"^(passed|FAILED|ignored|failed\(expected\)) test: '([^']+)'",
                               proc.stdout.decode(errors="replace"),re.M)
            assert proc.returncode==0 and len(results)==len(set(name for _,name in results))==35
            assert all(status in ("passed","ignored") for status,_ in results)
            outcomes.append(sorted(results))
            runs.append(dict(selected=mode,command=command(args,env),exit=proc.returncode,cases=len(results)))
        assert outcomes[0]==outcomes[1]==outcomes[2] and runs[0]["command"]==runs[2]["command"]
        (out/"verified.json").write_text(json.dumps(dict(runs=runs,cwd=str(fixture),case_ids=[n for _,n in outcomes[0]]),indent=2))


if __name__=="__main__":
    verify(*(Path(s).resolve() for s in sys.argv[1:]))
