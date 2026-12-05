import ctypes as C
from pathlib import Path
import sys, json, time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import run as base
nvrtc=C.CDLL(str(base.NVRTC))
P=C.c_void_p
for name,args in {
 'nvrtcCreateProgram':[C.POINTER(P),C.c_char_p,C.c_char_p,C.c_int,P,P],
 'nvrtcDestroyProgram':[C.POINTER(P)],
 'nvrtcCompileProgram':[P,C.c_int,C.POINTER(C.c_char_p)],
 'nvrtcGetProgramLogSize':[P,C.POINTER(C.c_size_t)],'nvrtcGetProgramLog':[P,P],
 'nvrtcGetLTOIRSize':[P,C.POINTER(C.c_size_t)],'nvrtcGetLTOIR':[P,P],
 'nvrtcGetPTXSize':[P,C.POINTER(C.c_size_t)],'nvrtcGetPTX':[P,P],
}.items():
 getattr(nvrtc,name).argtypes=args
 getattr(nvrtc,name).restype=C.c_int

def compile(source, options, lto=False):
 program=P()
 assert nvrtc.nvrtcCreateProgram(C.byref(program),source,b'benchmark.cu',0,None,None)==0
 options=[x.encode() for x in options]
 args=(C.c_char_p*len(options))(*options)
 start=time.perf_counter()
 status=nvrtc.nvrtcCompileProgram(program,len(options),args)
 elapsed=(time.perf_counter()-start)*1000
 size=C.c_size_t();nvrtc.nvrtcGetProgramLogSize(program,C.byref(size))
 log=C.create_string_buffer(size.value);nvrtc.nvrtcGetProgramLog(program,log)
 if status: raise RuntimeError(log.value.decode())
 suffix='LTOIR' if lto else 'PTX'
 assert getattr(nvrtc,'nvrtcGet'+suffix+'Size')(program,C.byref(size))==0
 data=C.create_string_buffer(size.value)
 assert getattr(nvrtc,'nvrtcGet'+suffix)(program,data)==0
 assert nvrtc.nvrtcDestroyProgram(C.byref(program))==0
 return data.raw,elapsed,log.value.decode()

if __name__=='__main__':
 source=(base.HERE/'harness/shaders/registers_48/reference.cu').read_bytes()
 for name,extra in [('frontend',[]),('optimized',['--gen-opt-lto'])]:
  options=['--gpu-architecture=compute_89','--std=c++17','--fmad=true','-w','--no-cache','--dlink-time-opt']+extra
  data,elapsed,log=compile(source,options,True)
  (HERE/(name+'.bc')).write_bytes(data)
  (HERE/(name+'-capture.json')).write_text(json.dumps(dict(options=options,log=log,bytes=len(data)),indent=2))
  print(name,len(data),data[:24].hex(),flush=True)
