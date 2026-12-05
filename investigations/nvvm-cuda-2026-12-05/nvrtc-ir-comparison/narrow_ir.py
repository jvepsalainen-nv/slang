"""Reduce the instcombine compile-time improvement to specific IR changes."""
from pathlib import Path
import sys,statistics,json,re
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'attribution'))
from replay import compile_ir
s=(HERE.parent/'attribution/registers_48/input.ll').read_text()
variants={'original':s}
for cast in ['zext','sext']:
    text=s
    for inst,index in [('56','53'),('59','55')]:
        old=f'  %{inst} = getelementptr [48 x float], [48 x float]* %slangLocal, i32 0, i32 %{index}'
        new=f'  %index{index} = {cast} i32 %{index} to i64\n  %{inst} = getelementptr [48 x float], [48 x float]* %slangLocal, i64 0, i64 %index{index}'
        assert old in text;text=text.replace(old,new)
    variants['update_gep_'+cast]=text
# Scalarize only the two aggregate descriptor loads, preserving read invariance.
text=s
for num,extract,slot in [('40','41',0),('65','66',1)]:
    start=text.index('  %'+num+' = load { float addrspace(1)*, i64 }')
    end=text.index('\n',text.index('  %'+extract+' = extractvalue',start))
    ty='{ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }'
    new=f'  %{num} = getelementptr inbounds {ty}, {ty} addrspace(4)* @SLANG_globalParams, i32 0, i32 {slot}, i32 0\n  %{extract} = load float addrspace(1)*, float addrspace(1)* addrspace(4)* %{num}, align 8, !invariant.load !2'
    text=text[:start]+new+text[end:]
variants['scalar_descriptor_loads']=text
# One-address controls isolate whether both local accesses must be normalized.
for inst,index in [('56','53'),('59','55')]:
    old=f'  %{inst} = getelementptr [48 x float], [48 x float]* %slangLocal, i32 0, i32 %{index}'
    new=f'  %index{index} = zext i32 %{index} to i64\n  %{inst} = getelementptr [48 x float], [48 x float]* %slangLocal, i32 0, i64 %index{index}'
    variants['zext_only_'+index]=s.replace(old,new)
out=HERE/'narrow';out.mkdir(exist_ok=True)
rows={name:[] for name in variants}
for name,text in variants.items():
    (out/(name+'.ll')).write_text(text)
    compile_ir(text.encode())
for n in range(7):
    names=list(variants);order=names[n%len(names):]+names[:n%len(names)]
    for name in order:
        times,ptx=compile_ir(variants[name].encode());rows[name].append(times)
        if name in ['original','update_gep_zext','update_gep_sext','zext_only_53','zext_only_55']:
            assert ptx==(HERE.parent/'attribution/registers_48/original.bin').read_bytes()
        (out/(name+'.ptx')).write_bytes(ptx)
for name,samples in rows.items():print(name,statistics.median(s['nvvmCompileProgram'] for s in samples),flush=True)
(out/'results.json').write_text(json.dumps(rows,indent=2))
