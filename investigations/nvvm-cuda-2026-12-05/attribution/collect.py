import sys, json, shutil, subprocess, statistics, hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run as base
from measure import Service
HERE=Path(__file__).resolve().parent
DIAG=HERE/'package/bin/slang-compiler.dll'
results=[]
for case in ['registers_48','registers_16','loops_8']:
    directory=HERE/case
    directory.mkdir(exist_ok=True)
    shutil.copyfile(base.HERE/'harness/shaders'/case/'main.slang',directory/'main.slang')
    expected=base.digest(base.HERE/'runs/ee0773cd154d'/case/'slang-nvvm.bin')
    for variant,library in [('original',base.PACKAGE/'bin/slang-compiler.dll'),('diagnostic',DIAG)]:
        env=dict(base.ENV)
        if variant=='diagnostic': env['SLANG_INVESTIGATION_TIMING']='1'
        output=directory/(variant+'.bin')
        cmd=list(map(str,[base.DRIVERS/'compare-profile.exe','slang-nvvm',library,'cuda','89',directory/'main.slang',output]))
        row=dict(case=case,variant=variant,cold=[],warm=[],compiler_sha256=base.digest(library))
        for n in range(3):
            proc=subprocess.run(cmd+['once'],env=env,capture_output=True,text=True,timeout=120)
            (directory/f'{variant}-cold-{n}.log').write_text(proc.stderr)
            assert proc.returncode==0, proc.stderr
            row['cold'].append(json.loads(proc.stdout))
            assert base.digest(output)==expected
        service=Service(cmd+['service'],env,directory/f'{variant}-warm.log',profiling=True)
        try:
            for _ in range(2): service.sample()
            for _ in range(10):
                row['warm'].append(service.sample())
                assert base.digest(output)==expected
        finally: service.close()
        results.append(row)
        (HERE/'measurements.json').write_text(json.dumps(results,indent=2))
        print(case,variant,'warm codegen',statistics.median(s['phases_ms']['code_generation'] for s in row['warm']),flush=True)
