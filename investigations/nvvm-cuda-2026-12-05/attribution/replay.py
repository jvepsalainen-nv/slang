"""Direct replay of captured NVVM IR; diagnostic controls never change suite shaders."""
import ctypes as C
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import run as base
nvvm=C.CDLL(str(base.NVVM))
P=C.c_void_p
for name,args in {
    'nvvmCreateProgram':[C.POINTER(P)], 'nvvmDestroyProgram':[C.POINTER(P)],
    'nvvmAddModuleToProgram':[P,C.c_char_p,C.c_size_t,C.c_char_p],
    'nvvmVerifyProgram':[P,C.c_int,C.POINTER(C.c_char_p)],
    'nvvmCompileProgram':[P,C.c_int,C.POINTER(C.c_char_p)],
    'nvvmGetCompiledResultSize':[P,C.POINTER(C.c_size_t)],
    'nvvmGetCompiledResult':[P,P],
    'nvvmGetProgramLogSize':[P,C.POINTER(C.c_size_t)],
    'nvvmGetProgramLog':[P,P],
}.items():
    getattr(nvvm,name).argtypes=args
    getattr(nvvm,name).restype=C.c_int

def compile_ir(ir, opt=3, verify=True):
    program=P()
    def check(code):
        if code:
            size=C.c_size_t(); nvvm.nvvmGetProgramLogSize(program,C.byref(size))
            buf=C.create_string_buffer(size.value);nvvm.nvvmGetProgramLog(program,buf)
            raise RuntimeError(str(code)+': '+buf.value.decode())
    stamps={}
    def call(name,*args):
        start=time.perf_counter();code=getattr(nvvm,name)(*args)
        stamps[name]=(time.perf_counter()-start)*1000
        check(code)
    call('nvvmCreateProgram',C.byref(program))
    try:
        call('nvvmAddModuleToProgram',program,ir,len(ir),b'slang-nvvm-input')
        options=(C.c_char_p*2)(b'-arch=compute_89',f'-opt={opt}'.encode())
        if verify: call('nvvmVerifyProgram',program,2,options)
        call('nvvmCompileProgram',program,2,options)
        size=C.c_size_t();call('nvvmGetCompiledResultSize',program,C.byref(size))
        buf=C.create_string_buffer(size.value);call('nvvmGetCompiledResult',program,buf)
        ptx=buf.raw[:-1]
    finally: call('nvvmDestroyProgram',C.byref(program))
    return stamps,ptx

def no_unroll(text, loops):
    # Attach a unique self-referencing loop node to each selected backedge.
    for n,block in enumerate(loops):
        number=10+n
        old=f'  br label %{block}\n'
        # Last branch to each header is its latch. Entry edge remains untouched.
        at=text.rindex(old)
        text=text[:at]+text[at:].replace(old,old.rstrip()+f', !llvm.loop !{number}\n',1)
        text+=f'\n!{number} = distinct !{{!{number}, !20}}\n'
    text+='\n!20 = !{!"llvm.loop.unroll.disable"}\n'
    return text

if __name__=='__main__':
    original=(HERE/'registers_48/input.ll').read_text()
    variants=[('original',original,3,True),('skip_verify',original,3,False),
        ('opt0',original,0,True),
        ('no_unroll_init',no_unroll(original,['block3']),3,True),
        ('no_unroll_update',no_unroll(original,['block8']),3,True),
        ('no_unroll_both',no_unroll(original,['block3','block8']),3,True),
        ('registers16',(HERE/'registers_16/input.ll').read_text(),3,True)]
    out=HERE/'replay';out.mkdir(exist_ok=True)
    records={name:dict(opt=opt,verify=verify,samples=[]) for name,_,opt,verify in variants}
    for name,text,opt,verify in variants:
        (out/(name+'.ll')).write_text(text)
        compile_ir(text.encode(),opt,verify) # discarded first-use warmup
    for rotation in range(7):
        for name,text,opt,verify in variants[rotation:]+variants[:rotation]:
            stamps,ptx=compile_ir(text.encode(),opt,verify)
            (out/(name+'.ptx')).write_bytes(ptx)
            if name in ('original','skip_verify'):
                assert ptx==(HERE/'registers_48/original.bin').read_bytes()
            records[name]['samples'].append(stamps)
            records[name]['ptx_sha256']=hashlib.sha256(ptx).hexdigest()
            records[name]['ptx_bytes']=len(ptx)
    for name,row in records.items():
        row['median_ms']={key:statistics.median(s[key] for s in row['samples']) for key in row['samples'][0]}
        print(name,row['median_ms']['nvvmCompileProgram'],row['ptx_bytes'],flush=True)
    (out/'results.json').write_text(json.dumps(records,indent=2))
