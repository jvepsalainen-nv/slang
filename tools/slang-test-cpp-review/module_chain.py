"""Record native depfiles and module digests for both protected import chains and reference controls."""
import hashlib
import json
from pathlib import Path
import sys
from isolation_controls import run


def controls(exe, repo, root):
    group_dir = "tests/library"
    names = [f"{group_dir}/precompiled-{backend}-generics.slang" for backend in ("dxil","spirv")]
    inputs = {n:(repo/n).read_text() for n in names}
    producer = group_dir + "/export-library-generics.slang"
    rows = []
    for mode in ("original-with-depfile","hidden-source","source-only","absent-module"):
        suite = root/mode
        lib = suite/group_dir
        lib.mkdir(parents=True)
        if mode in ("original-with-depfile","source-only"):
            (suite/producer).write_bytes((repo/producer).read_bytes())
        elif mode == "hidden-source":
            # The compiler can compile this explicit input but its directory is not on
            # either consumer's import path. Each consumer has only the serialized module.
            (suite/"inputs").mkdir()
            (suite/"inputs/producer.slang").write_bytes((repo/producer).read_bytes())
        for backend,name in zip(("dxil","spirv"),names):
            lines=[]
            for line in inputs[name].splitlines():
                if line.startswith("//TEST") and producer+" -o" in line:
                    if mode in ("absent-module","source-only"):
                        continue
                    if mode=="hidden-source":
                        line=line.replace(producer, "inputs/producer.slang")
                if line.startswith("//TEST") and f"-o {group_dir}/linked." in line:
                    line+=f" -depfile {group_dir}/{backend}.d"
                lines.append(line)
            (suite/name).write_text("\n".join(lines)+"\n")
        result=run(exe,suite,suite/"log",2,names)
        records=result["records"]
        producers=[e for e in records if e["event"]=="module_produced"]
        consumers=[e for e in records if e["event"]=="module_input_verified"]
        if mode in ("original-with-depfile","hidden-source"):
            assert len(producers)==len(consumers)==2 and len({p["sha1"] for p in producers})==2
            for name in names:
                product=next(p for p in producers if p["case"]==name)
                checks=[p for p in consumers if p["case"].startswith(name+".")]
                assert len(checks)==1 and product["sha1"]==checks[0]["observed_sha1"]==checks[0]["expected_sha1"]
        if mode in ("original-with-depfile","source-only"):
            assert result["exit"]==0,result["log"]
            wanted="export-library-generics.slang-module" if mode=="original-with-depfile" else "export-library-generics.slang"
            for backend in ("dxil","spirv"):
                assert (lib/(backend+".d")).read_text().rstrip().endswith(wanted)
        else:
            assert result["exit"]!=0 and result["log"].count("FAILED test:")==2,result["log"]
        rows.append(dict(mode=mode,command=result["command"],exit=result["exit"],
                         products=producers,checks=consumers,
                         depfiles={p.name:p.read_text(errors="replace") for p in sorted(lib.glob("*.d"))},
                         linked_output_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(lib.glob("linked.*"))},
                         log=result["log"][-4500:]))
        (root/"summary.json").write_text(json.dumps(rows,indent=2))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("exe","repo","out","harness"):
        parser.add_argument(name,type=lambda p:Path(p).resolve())
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        controls(args.exe,args.repo,args.out)
