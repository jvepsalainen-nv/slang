"""Test LLVM14 IR preparation, never modify benchmark shaders."""
from pathlib import Path
import sys,subprocess,re,json,statistics,time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'attribution'))
from replay import compile_ir
ROOT=HERE.parents[2]
OPT=ROOT/'build/nvvm-provider/llvm-build/Release/bin/opt.exe'
source=HERE.parent/'attribution/registers_48/input.ll'
out=HERE/'canonicalization';out.mkdir(exist_ok=True)
pipelines={
 'mem2reg':['-mem2reg'],
 'instcombine':['-instcombine'],
 'simplifycfg':['-simplifycfg'],
 'simplify':['-mem2reg','-instcombine','-simplifycfg'],
 'rotate':['-mem2reg','-instcombine','-simplifycfg','-loop-rotate'],
 'o1':['-O1'],
 'o2':['-O2'],
}
variants={'original':source.read_bytes()}
results={}
for name,args in pipelines.items():
    dest=out/(name+'.ll')
    start=time.perf_counter()
    proc=subprocess.run([str(OPT),'-enable-new-pm=0','-S',*args,str(source),'-o',str(dest)],capture_output=True,text=True)
    wall=(time.perf_counter()-start)*1000
    results[name]=dict(args=args,opt_process_ms=wall,log=proc.stderr)
    if proc.returncode:continue
    text=dest.read_text()
    # Strip only attributes added after the LLVM7 dialect; no program operations change.
    text=re.sub(r'\b(?:nofree|nosync|mustprogress|willreturn)\b', '', text)
    dest.with_suffix('.compat.ll').write_text(text)
    try:
        times,ptx=compile_ir(text.encode())
        variants[name]=text.encode()
    except Exception as e:results[name]['error']=str(e)
    print(name,results[name].get('error','accepted'),flush=True)
for name in variants:
    results.setdefault(name,{})['samples']=[]
    compile_ir(variants[name])
for rotation in range(7):
    names=list(variants);order=names[rotation%len(names):]+names[:rotation%len(names)]
    for name in order:
        times,ptx=compile_ir(variants[name]);results[name]['samples'].append(times)
        (out/(name+'.ptx')).write_bytes(ptx)
for name,row in results.items():
    if row.get('samples'):
        row['vendor_compile_median_ms']=statistics.median(s['nvvmCompileProgram'] for s in row['samples'])
        print(name,row['vendor_compile_median_ms'],flush=True)
(out/'results.json').write_text(json.dumps(results,indent=2))
