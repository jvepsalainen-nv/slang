"""Supplement cache/IR findings with explicit no-cache and fresh-cache controls."""
from pathlib import Path
import sys,os,json,statistics,uuid,hashlib
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import run as base
from measure import Service
from nvrtc_capture import compile
source=(base.HERE/'harness/shaders/registers_48/reference.cu').read_bytes()
options=['--gpu-architecture=compute_89','--std=c++17','--fmad=true','-w','--no-cache']
rows={}
for name,extra,lto in [('no_cache_ptx',[],False),('lto_frontend',['--dlink-time-opt'],True),('lto_optimized',['--dlink-time-opt','--gen-opt-lto'],True)]:
    compile(source,options+extra,lto)
    rows[name]=dict(options=options+extra,samples_ms=[])
for n in range(7):
    names=list(rows);order=names[n%3:]+names[:n%3]
    for name in order:
        lto=name!='no_cache_ptx'
        blob,elapsed,log=compile(source,rows[name]['options'],lto)
        if not lto:assert blob==(base.HERE/'runs/ee0773cd154d/registers_48/nvrtc.bin').read_bytes()
        rows[name]['samples_ms'].append(elapsed)
        rows[name]['bytes']=len(blob)
        rows[name]['median_ms']=statistics.median(rows[name]['samples_ms'])
(HERE/'path-checks.json').write_text(json.dumps(rows,indent=2))
for name,row in rows.items():print(name,row['median_ms'],flush=True)
fresh=HERE/('fresh-cache-'+uuid.uuid4().hex[:8]);fresh.mkdir()
directory=HERE/'nvrtc-default'
env=dict(base.ENV,CUDA_CACHE_PATH=str(fresh));env.pop('CUDA_CACHE_DISABLE',None)
result=dict(path=str(fresh),processes=[])
for n in range(2):
    service=Service(base.command('nvrtc',directory,'service'),env,HERE/f'fresh-cache-{n}.log')
    try:result['processes'].append([service.sample() for _ in range(4)])
    finally:service.close()
result['cache_files']=[str(f.relative_to(fresh)) for f in fresh.rglob('*') if f.is_file()]
(HERE/'fresh-cache.json').write_text(json.dumps(result,indent=2))
print('fresh cache',[[s['api_ms'] for s in r] for r in result['processes']],flush=True)
