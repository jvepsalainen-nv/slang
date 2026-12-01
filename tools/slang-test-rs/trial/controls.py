"""Run disposable paired failure controls against the same Slang distribution."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

SHADER = """//TEST:COMPARE_COMPUTE(targets=cpu):-output-using-type
//TEST_INPUT: set output = out ubuffer(data=[0 0],stride=4)
RWStructuredBuffer<int> output;
[numthreads(1,1,1)] void computeMain(){output[0]=42;output[1]=7;}
"""
BASE = "//TEST:SIMPLE:file-placeholder\n"
CASES = {
    "good-prefix.slang": (SHADER, "type: int32_t\n42\n"),
    "wrong-buffer.slang": (SHADER, "type: int32_t\n43\n"),
    "missing-baseline.slang": (SHADER, None),
    "expected-failure.slang": (SHADER, "type: int32_t\n43\n"),
    "wrong-exit.slang": ("//TEST:SIMPLE(filecheck=CHECK,exit-code=2):-version\n//CHECK: result code =\n", None),
    "diagnostic.slang": ("//DIAGNOSTIC_TEST:SIMPLE(diag=ERR,non-exhaustive):\nstruct T { Bad member; }\n//ERR: undefined identifier\n", None),
    "sequence.slang": ("//TEST:COMPILE:$dirname/sequence.slang -entry computeMain -stage compute -target spirv -o sequence.actual.spv\n//TEST:SIMPLE(filecheck=CHECK):-entry computeMain -stage compute -target spirv-asm\n//CHECK: OpEntryPoint\n[numthreads(1,1,1)] void computeMain(){}\n", None),
    "known-skip.slang": ("//DISABLE_TEST:SIMPLE:\n", None),
}
# Declare outcomes before launching either implementation.
EXPECT = {"wrong-buffer":"failed","missing-baseline":"failed","expected-failure":"expected-failure",
          "wrong-exit":"failed","good-prefix":"passed","diagnostic":"passed","sequence":"passed","known-skip":"ignored"}
def run(options):
    b = options.bin_dir.resolve()
    exe = ".exe" if os.name=="nt" else ""
    options.output.mkdir(parents=True,exist_ok=False)
    summary={}
    for arm,runner in [("A",b/("slang-test"+exe)),("B",options.rust.resolve())]:
        root=options.output/arm
        cases=root/"controls"
        cases.mkdir(parents=True)
        for file,(source,expected) in CASES.items():
            (cases/file).write_text(source)
            if expected is not None: (cases/(file+".expected.txt")).write_text(expected)
        # The single-worker Windows C++ reporter uses native path separators.
        keys={"controls/expected-failure.slang (cpu)",str(Path("controls")/"expected-failure.slang (cpu)")}
        (cases/"expected.txt").write_text("\n".join(sorted(keys))+"\n")
        # A separate subdirectory makes all fault ordinals independent of shader failure controls.
        faults=root/"faults"
        faults.mkdir()
        for i in range(6):
            (faults/f"{i}.slang").write_text("//TEST:SIMPLE(filecheck=OUT):-target spirv-asm -entry main -stage compute\n//OUT: OpEntryPoint\n[numthreads(1,1,1)] void main(){}\n")
        hooks=[("controls",None,None),("empty",None,None),("clean",None,None),
               ("transient","DIE",3),("repeated","DIE",1),("malformed","GARBLE",1)]
        if os.name!="nt":hooks += [("signal-transient","KILL",3),("signal-repeated","KILL",1)]
        for label,hook,ordinal in hooks:
            control=label=="controls"
            target="controls" if control else "faults"
            args=[str(runner),"-test-dir",target,"-use-test-server","-server-count","1","-api","cpu","-disable-retries"]
            if arm=="B": args+=["--bin-dir",str(b),"--events",str(root/(label+".jsonl"))]
            if control: args+=["-expected-failure-list","controls/expected.txt"]
            args+=[target+"/" if label!="empty" else "does-not-exist/"]
            env=os.environ.copy()
            if hook: env["SLANG_TEST_SERVER_"+hook+"_ON_REQUEST"]=str(ordinal)
            log=root/(label+".log")
            with log.open("wb") as stream:
                p=subprocess.run(args,cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=240)
            rows={}
            if arm=="B":
                ev=[json.loads(l) for l in (root/(label+".jsonl")).read_text().splitlines()]
                rows={i["case"]:i["status"] for i in ev if i["event"]=="final"}
            else:
                for status,key in re.findall(r"^(passed|FAILED|failed\(expected\)|ignored) test: '([^']+)'",log.read_text(errors="replace"),re.M):
                    rows[key.replace("\\","/")]={"FAILED":"failed","failed(expected)":"expected-failure"}.get(status,status)
            mismatches=[]
            if control:
                for key,want in EXPECT.items():
                    got=[v for k,v in rows.items() if k.startswith(f"controls/{key}.slang")]
                    if got!=[want]*(2 if key=="sequence" else 1):mismatches.append(dict(key=key,want=want,got=got))
            else:
                want="failed" if label in ("malformed","repeated","signal-repeated") else "passed"
                if len(rows)!=(0 if label=="empty" else 6) or any(v!=want for v in rows.values()): mismatches.append(dict(want=want,got=rows))
            if (p.returncode!=0)!=(control or label in ("repeated","malformed","signal-repeated")): mismatches.append(dict(exit=p.returncode))
            summary[f"{arm}-{label}"]=dict(exit=p.returncode,results=rows,discrepancies=mismatches)
    (options.output/"summary.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps({k:v["discrepancies"] for k,v in summary.items()}))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("bin_dir","rust","output"):p.add_argument(arg,type=Path)
    from host_lock import local_experiment
    with local_experiment():
        run(p.parse_args())
