"""Bounded NVVM investigation; never writes to the compiler-comparison suite."""
import argparse
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE/'harness'))
from measure import Service, digest, summary, validate_record

CASES = ['registers_16','registers_48','loops_8','loops_32','material_8','material_32']
BATCHES = dict(registers_16=32,registers_48=8,loops_8=256,loops_32=64,material_8=2048,material_32=512)
IMPL = ['slang-nvvm','slang','nvrtc']
PACKAGE = HERE/'package'
DRIVERS = HERE/'harness-build/Release'
NVRTC = Path('C:/Program Files/NVIDIA GPU Computing Toolkit/CUDA/v13.0/bin/x64/nvrtc64_130_0.dll')
NVVM = HERE/'cuda/libnvvm-windows-x86_64-13.0.48-archive/nvvm/bin/x64/nvvm64_40_0.dll'
PROVIDER = PACKAGE/'bin/slang-llvm-nvvm.dll'
LIBRARY = {'slang':PACKAGE/'bin/slang-compiler.dll','slang-nvvm':PACKAGE/'bin/slang-compiler.dll','nvrtc':NVRTC}
ENV = dict(os.environ, MATCHED_NVRTC=str(NVRTC.with_suffix('')), MATCHED_NVVM=str(NVVM),
           MATCHED_DXC='C:/VulkanSDK/1.4.357.0/Bin', SLANG_NVVM_BUILDER_PATH=str(PROVIDER),
           LIBNVVM_HOME=str(NVVM.parents[3]))
ENV['PATH'] = ';'.join(map(str,[PACKAGE/'bin',NVRTC.parent,NVVM.parent]))+';'+ENV['PATH']


def write(path, data):
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8')
    temporary.replace(path)


def command(impl, directory, mode='once', profile=False):
    driver=DRIVERS/('compare-profile.exe' if profile else 'compare-compile.exe')
    source=directory/('reference.cu' if impl=='nvrtc' else 'main.slang')
    output=directory/(impl+('-profile.bin' if profile else '.bin'))
    return list(map(str,[driver,impl,LIBRARY[impl],'cuda','89',source,output,mode]))


def once(impl,directory,profile=False,env=ENV):
    start=time.perf_counter()
    process=subprocess.run(command(impl,directory,profile=profile),env=env,capture_output=True,text=True,timeout=180)
    wall=(time.perf_counter()-start)*1000
    with (directory/(impl+'-compile.log')).open('a',encoding='utf-8') as log:
        log.write(process.stderr)
    if process.returncode: raise RuntimeError(impl+': '+process.stderr)
    record=validate_record(json.loads(process.stdout),profiling=profile)
    record['command_ms']=wall
    return record


def profile(impl,directory,expected):
    def accept(record):
        assert record['compiler_kind']==impl
        assert Path(record['compiler_library']).resolve()==LIBRARY[impl].resolve()
        if impl!='nvrtc':
            downstream=NVVM if impl=='slang-nvvm' else NVRTC
            assert Path(record['downstream_library']).resolve()==downstream.resolve()
        if impl=='slang-nvvm': assert Path(record['provider_library']).resolve()==PROVIDER.resolve()
        assert digest(directory/(impl+'-profile.bin'))==expected
        assert all(math.isfinite(v) and v>=0 for v in record['phases_ms'].values())
        assert math.isclose(sum(record['phases_ms'].values()),record['api_ms'],rel_tol=1e-8)
        return record
    data={'cold':[accept(once(impl,directory,profile=True)) for _ in range(3)],'warm':[]}
    service=Service(command(impl,directory,'service',True),ENV,directory/(impl+'-profile-service.log'),profiling=True)
    try:
        for _ in range(2): service.sample()
        data['warm']=[accept(service.sample()) for _ in range(3)]
    finally: service.close()
    return data


def runtime(impl,case,directory,batch,samples,round_index):
    args=[DRIVERS/'compare-runtime.exe','cuda',case,directory,directory/(impl+'.bin'),2097152,batch,samples]
    process=subprocess.run(list(map(str,args)),env=ENV,capture_output=True,text=True,timeout=600)
    (directory/f'{impl}-runtime-{round_index}.log').write_text(process.stderr,encoding='utf-8')
    if process.returncode: raise RuntimeError(impl+': '+process.stderr)
    data=json.loads(process.stdout)
    assert data['validated']
    assert all(math.isfinite(v) and v>0 for v in data['gpu_ms'])
    data['round']=round_index
    return data


def measure(case,directory,batch,smoke=False):
    shutil.copytree(HERE/'harness/shaders'/case,directory)
    count=1 if smoke else 5
    rounds=1 if smoke else 3
    compiled={impl:{mode:dict(samples=[],hashes=[]) for mode in ['cold','warm']} for impl in IMPL}
    for rotation in range(rounds):
        order=IMPL[rotation:]+IMPL[:rotation]
        for sample_index in range(count):
            order_sample=order[sample_index%3:]+order[:sample_index%3]
            for impl in order_sample:
                sample=once(impl,directory)
                sample['round']=rotation
                compiled[impl]['cold']['samples'].append(sample)
                compiled[impl]['cold']['hashes'].append(digest(directory/(impl+'.bin')))
        services={}
        try:
            for impl in order:
                services[impl]=Service(command(impl,directory,'service'),ENV,directory/f'{impl}-warm-{rotation}.log')
                for _ in range(2): services[impl].sample()
            for sample_index in range(count):
                for impl in order[sample_index%3:]+order[:sample_index%3]:
                    sample=services[impl].sample();sample['round']=rotation
                    compiled[impl]['warm']['samples'].append(sample)
                    compiled[impl]['warm']['hashes'].append(digest(directory/(impl+'.bin')))
        finally:
            for service in services.values(): service.close()
    for impl in IMPL:
        hashes={h for mode in compiled[impl].values() for h in mode['hashes']}
        assert len(hashes)==1, f'{impl}: cold/warm binary changed'
        ptx=(directory/(impl+'.bin')).read_bytes()
        assert re.search(rb'\.target\s+sm_89\b',ptx), f'{impl}: wrong PTX target'
        for mode in compiled[impl].values():
            mode['timers']={key:summary([s[key] for s in mode['samples']]) for key in ['api_ms','command_ms']}
    gpu={impl:[] for impl in IMPL}
    for rotation in range(rounds):
        for impl in IMPL[rotation:]+IMPL[:rotation]:
            gpu[impl].append(runtime(impl,case,directory,batch,3 if smoke else 10,rotation))
    identities={(s['compiler'],s['rhi'],s['adapter'],s['timestamp_frequency']) for samples in gpu.values() for s in samples}
    assert len(identities)==1
    gpu_summary={impl:summary([v for s in gpu[impl] for v in s['gpu_ms']]) for impl in IMPL}
    phases={impl:profile(impl,directory,digest(directory/(impl+'.bin'))) for impl in IMPL}
    return dict(case=case,complete=True,batch=batch,elements=2097152,compile=compiled,runtime=gpu,
                runtime_summary=gpu_summary,lifecycle=phases,
                stable=all(s['relative_mad']<=0.05 and s['median']*batch>=20 for s in gpu_summary.values()))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases',nargs='+',choices=CASES,default=CASES)
    parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--batch-scale',type=int,default=1)
    args=parser.parse_args()
    output=HERE/'runs'/uuid.uuid4().hex[:12];output.mkdir(parents=True)
    version=subprocess.check_output([str(PACKAGE/'bin/slangc.exe'),'-version'],env=ENV,stderr=subprocess.STDOUT,text=True).strip()
    data=dict(schema='nvvm-investigation-1',created=datetime.datetime.now(datetime.timezone.utc).isoformat(),
              complete=False,smoke=args.smoke,revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
              compiler=version,environment=dict(host=platform.node(),os=platform.platform(),gpu_driver='610.88'),
              policy=dict(arch='89',optimization='O3',floating_point='default: FTZ off; precise div/sqrt; FMA allowed',
                          compile_samples_per_round=1 if args.smoke else 5,rounds=1 if args.smoke else 3,
                          gpu_samples_per_round=3 if args.smoke else 10,profile_samples=3,min_batch_ms=20,max_mad=0.05),
              sources=json.loads((HERE/'shader-hashes.json').read_text()),
              source_suite_revision=subprocess.check_output(['git','rev-parse','b77fd63e4'],cwd=ROOT,text=True).strip(),
              dependencies={str(p):digest(p) for p in [NVRTC.parent/'nvrtc-builtins64_130.dll',NVVM.parents[2]/'libdevice/libdevice.10.bc']},
              collector={str(p):digest(p) for p in [Path(__file__),HERE/'harness/measure.py']},
              binaries={str(p):digest(p) for p in list(set(LIBRARY.values()))+[NVVM,PROVIDER,DRIVERS/'compare-compile.exe',DRIVERS/'compare-runtime.exe',DRIVERS/'compare-profile.exe']},
              harness={p.name:digest(p) for p in (HERE/'harness/native').iterdir()},rows=[])
    write(output/'results.json',data)
    failures=[]
    for case in args.cases:
        print(case+': measuring three compiler paths',flush=True)
        try:
            batch=BATCHES[case]*args.batch_scale
            assert batch<=2048
            row=measure(case,output/case,batch,args.smoke)
            assert all(s['compiler'].lstrip('v')==version.lstrip('v') for samples in row['runtime'].values() for s in samples)
        except Exception as error:
            row=dict(case=case,complete=False,error=repr(error));failures.append(case)
        data['rows'].append(row);write(output/'results.json',data)
        print(case+': '+('validated; stable='+str(row['stable']) if row['complete'] else row['error']),flush=True)
    data['complete']=not failures;write(output/'results.json',data)
    print(output,flush=True)
    if failures: raise SystemExit(1)


if __name__=='__main__': main()
