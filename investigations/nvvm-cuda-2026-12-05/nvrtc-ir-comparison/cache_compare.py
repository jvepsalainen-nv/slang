"""Matched original harness comparisons with vendor cache policy explicit."""
from pathlib import Path
import sys,shutil,json,statistics,subprocess,time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import run as base
from measure import Service
configs=[(impl,cache) for impl in ['slang-nvvm','slang','nvrtc'] for cache in ['default','disabled']]
rows={}
for impl,cache in configs:
    name=impl+'-'+cache
    directory=HERE/'matched'/name
    shutil.copytree(base.HERE/'harness/shaders/registers_48',directory,dirs_exist_ok=True)
    rows[name]=dict(implementation=impl,cache=cache,cold=[],warm=[],hashes=[])
for rotation in range(3):
    order=configs[rotation:]+configs[:rotation]
    for impl,cache in order:
        name=impl+'-'+cache;row=rows[name];directory=HERE/'matched'/name
        env=dict(base.ENV)
        if cache=='disabled':env['CUDA_CACHE_DISABLE']='1'
        else:env.pop('CUDA_CACHE_DISABLE',None)
        expected=base.digest(base.HERE/'runs/ee0773cd154d/registers_48'/(impl+'.bin'))
        for n in range(3):
            start=time.perf_counter()
            process=subprocess.run(base.command(impl,directory),env=env,capture_output=True,text=True,timeout=120)
            assert process.returncode==0,process.stderr
            sample=json.loads(process.stdout);sample['command_ms']=(time.perf_counter()-start)*1000
            sample['round']=rotation;row['cold'].append(sample)
            assert base.digest(directory/(impl+'.bin'))==expected
        service=Service(base.command(impl,directory,'service'),env,directory/f'warm-{rotation}.log')
        try:
            for _ in range(2):service.sample()
            for _ in range(5):
                sample=service.sample();sample['round']=rotation;row['warm'].append(sample)
                h=base.digest(directory/(impl+'.bin'));assert h==expected;row['hashes'].append(h)
        finally:service.close()
        (HERE/'cache-comparison.json').write_text(json.dumps(rows,indent=2))
        print(rotation,name,'warm ms',statistics.median(s['api_ms'] for s in row['warm']),flush=True)
