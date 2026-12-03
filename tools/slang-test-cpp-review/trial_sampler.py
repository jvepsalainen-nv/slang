"""Run one invocation in a fresh Windows Job Object and record whole-tree peak commit."""
import ctypes as C
from ctypes import wintypes as W
import json
import msvcrt
from pathlib import Path
import subprocess
import sys
import time

class Basic(C.Structure):
    _fields_ = [('process_time', C.c_int64), ('job_time', C.c_int64), ('flags', W.DWORD),
                ('min_ws', C.c_size_t), ('max_ws', C.c_size_t), ('process_limit', W.DWORD),
                ('affinity', C.c_size_t), ('priority', W.DWORD), ('schedule', W.DWORD)]
class Extended(C.Structure):
    _fields_ = [('basic', Basic), ('io', C.c_uint64 * 6), ('process_memory', C.c_size_t),
                ('job_memory', C.c_size_t), ('peak_process', C.c_size_t), ('peak_job', C.c_size_t)]
class Accounting(C.Structure):
    _fields_ = [('times', C.c_int64 * 4), ('faults', W.DWORD), ('total', W.DWORD),
                ('active', W.DWORD), ('terminated', W.DWORD)]

class ProcessIdList(C.Structure):
    _fields_ = [('assigned',W.DWORD),('count',W.DWORD),('pids',C.c_size_t*2048)]
class MemoryCounters(C.Structure):
    _fields_ = [('cb',W.DWORD),('faults',W.DWORD),('peak_ws',C.c_size_t),('ws',C.c_size_t),
                ('quota',C.c_size_t*4),('pagefile',C.c_size_t),('peak_pagefile',C.c_size_t),('private',C.c_size_t)]
def sample(k,job,include_all=False):
    ids=ProcessIdList()
    if not k.QueryInformationJobObject(job,3,C.byref(ids),C.sizeof(ids),None):
        return dict(error=C.get_last_error())
    rows=[]
    for pid in ids.pids[:ids.count]:
        handle=k.OpenProcess(0x1000|0x10,False,pid)
        if not handle:continue
        handle=W.HANDLE(handle)
        try:
            path=C.create_unicode_buffer(1024)
            length=W.DWORD(len(path))
            if not k.QueryFullProcessImageNameW(handle,0,path,C.byref(length)):continue
            name=Path(path.value).name
            if include_all or name.lower()=='test-server.exe':
                mem=MemoryCounters();mem.cb=C.sizeof(mem)
                ok=k.K32GetProcessMemoryInfo(handle,C.byref(mem),mem.cb)
                rows.append(dict(pid=pid,name=name,private_bytes=mem.private if ok else None))
        finally:k.CloseHandle(handle)
    return dict(processes=ids.assigned,sampled=rows)

def measure(cwd, path, command, affinity=None, samples_enabled=True, deadline_s=2400, env=None):
    import _winapi
    k = C.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = W.HANDLE
    k.OpenProcess.restype = W.HANDLE
    job = W.HANDLE(k.CreateJobObjectW(None, None))
    if not job.value:
        raise C.WinError(C.get_last_error())
    def check(result):
        if not result:
            raise C.WinError(C.get_last_error())
    extended = Extended()
    extended.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if affinity is not None:
        extended.basic.flags |= 0x10  # JOB_OBJECT_LIMIT_AFFINITY, including descendants
        extended.basic.affinity = affinity
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    hp = ht = None
    live = None
    from windows_telemetry import Telemetry
    from windows_activity import Activity
    telemetry = Telemetry()
    activity = Activity()
    try:
        check(k.SetInformationJobObject(job, 9, C.byref(extended), C.sizeof(extended)))
        with path.with_suffix('.log').open('wb') as log, open('NUL','rb') as null:
            si = subprocess.STARTUPINFO()
            si.dwFlags = subprocess.STARTF_USESTDHANDLES
            si.hStdOutput = si.hStdError = msvcrt.get_osfhandle(log.fileno())
            si.hStdInput = msvcrt.get_osfhandle(null.fileno())
            import os
            handles = [si.hStdOutput, si.hStdInput]
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            si.lpAttributeList = {'handle_list': handles}
            start_utc_ns = time.time_ns()
            start = time.perf_counter()
            hp, ht, pid, _ = _winapi.CreateProcess(None, subprocess.list2cmdline(command), None, None,
                True, 4 | subprocess.CREATE_NO_WINDOW,
                env, str(cwd), si)
            try:
                check(k.AssignProcessToJobObject(job, W.HANDLE(hp)))
                if affinity is not None:
                    actual, system = C.c_size_t(), C.c_size_t()
                    check(k.GetProcessAffinityMask(W.HANDLE(hp), C.byref(actual), C.byref(system)))
                    if actual.value != affinity:
                        raise ValueError(f'coordinator affinity {actual.value:#x} differs from job mask {affinity:#x}')
            except BaseException:
                _winapi.TerminateProcess(hp, 2)
                raise
            if k.ResumeThread(W.HANDLE(ht)) == -1:
                raise C.WinError(C.get_last_error())
            samples=[]; scheduler_samples=[]; next_memory=2.0
            live=path.with_suffix(".activity-live.jsonl").open("w",encoding="utf-8",buffering=1)
            window_begin=0;last_stamp=last_usage=0.0
            observer_start=time.process_time()
            stop_request=path.with_suffix(".stop-request.json")
            interrupted=None
            sti=Path(command[0]).name.lower()=="sti.exe"
            while _winapi.WaitForSingleObject(hp, 250 if samples_enabled else 1000) == 258:
                if time.perf_counter() - start > deadline_s:
                    interrupted = {"reason": f"external {deadline_s}-second suite deadline"}
                    check(k.TerminateJobObject(job, 125))
                    continue
                if not samples_enabled:
                    continue
                cpu=Accounting();ids=ProcessIdList()
                check(k.QueryInformationJobObject(job,1,C.byref(cpu),C.sizeof(cpu),None))
                check(k.QueryInformationJobObject(job,3,C.byref(ids),C.sizeof(ids),None))
                t=time.perf_counter()-start
                usage=sum(cpu.times[:2])/10_000_000
                scheduler_samples.append(dict(t_s=t,tree_cpu_s=usage,
                    **activity.sample(set(ids.pids[:ids.count]),pid,sti)))
                if t>=next_memory:
                    if interrupted is None and stop_request.exists():
                        interrupted=json.loads(stop_request.read_text(encoding="utf-8-sig"))
                        _winapi.TerminateProcess(hp,125)
                    samples.append(dict(t_s=t,tree_cpu_s=usage,**sample(k,job),**telemetry.sample()))
                    window=scheduler_samples[window_begin:]
                    point=dict(t_s=t,core_equivalents=(usage-last_usage)/(t-last_stamp),
                        avg_cores_so_far=usage/t,logical_cpus=os.cpu_count(),
                        alive_native_workers=window[-1]["worker_live"],
                        mean_native_workers_running=sum(s["worker_running"] for s in window)/len(window),
                        mean_job_groups_running=sum(s["job_running"] for s in window)/len(window),
                        mean_groups_receiving_cpu=sum(s["job_cpu_active_interval"] for s in window)/len(window),
                        nvidia=samples[-1]["nvidia"])
                    live.write(json.dumps(point)+"\n")
                    window_begin=len(scheduler_samples);last_stamp=t;last_usage=usage
                    next_memory=t+2.0
            parent_wall = time.perf_counter()-start
            rc = _winapi.GetExitCodeProcess(hp)
            accounting = Accounting()
            deadline = time.monotonic() + 15
            while True:
                check(k.QueryInformationJobObject(job, 1, C.byref(accounting), C.sizeof(accounting), None))
                if not accounting.active or time.monotonic() >= deadline:
                    break
                time.sleep(.05)
            check(k.QueryInformationJobObject(job, 9, C.byref(extended), C.sizeof(extended), None))
            record = dict(command=command, pid=pid, exit_code=rc, wall_s=time.perf_counter()-start,
                          parent_wall_s=parent_wall,peak_job_commit_bytes=extended.peak_job, processes=accounting.total,
                          surviving_descendants=accounting.active)
            if affinity is not None:
                if not extended.basic.flags & 0x10 or extended.basic.affinity != affinity:
                    raise RuntimeError("Affinity limit missing from job at exit")
                record["job_affinity_mask"] = hex(extended.basic.affinity)
                record["coordinator_affinity_mask"] = hex(actual.value)
            if interrupted is not None:record["supervisor_intervention"]=interrupted
            record["observer_cpu_s"]=time.process_time()-observer_start
            record["logical_cpus"]=os.cpu_count()
            record["tree_user_cpu_s"] = accounting.times[0] / 10_000_000
            record["tree_kernel_cpu_s"] = accounting.times[1] / 10_000_000
            times = [C.c_uint64() for _ in range(4)]
            check(k.GetProcessTimes(W.HANDLE(hp), *(C.byref(t) for t in times)))
            record["launch_utc_ns"] = start_utc_ns
            record["process_creation_utc_ns"] = (times[0].value - 116444736000000000) * 100
            record["samples_enabled"] = samples_enabled
            record["parent_cpu_s"] = (times[2].value + times[3].value) / 10_000_000
            record["survivors"]=sample(k,job,include_all=True)
            verified_empty=record["wall_s"]
            if record["surviving_descendants"]:
                check(k.TerminateJobObject(job,125))
                deadline=time.monotonic()+5
                while True:
                    check(k.QueryInformationJobObject(job,1,C.byref(accounting),C.sizeof(accounting),None))
                    if not accounting.active or time.monotonic()>=deadline:
                        break
                    time.sleep(.01)
                verified_empty=None if accounting.active else time.perf_counter()-start
            record["remaining_after_cleanup"]=accounting.active
            record["verified_tree_empty_s"]=verified_empty
            path.with_suffix('.activity.json').write_text(json.dumps(scheduler_samples))
            path.with_suffix('.workers.json').write_text(json.dumps(samples))
            path.with_suffix('.json').write_text(json.dumps(record, indent=2))
            return rc or int(bool(record["surviving_descendants"]))
    finally:
        if live:live.close()
        telemetry.close()
        if ht: _winapi.CloseHandle(ht)
        if hp: _winapi.CloseHandle(hp)
        k.CloseHandle(job)
