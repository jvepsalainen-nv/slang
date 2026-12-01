"""Sample concurrent Slang worker CPU activity from one Windows scheduler snapshot per tick."""
import ctypes as C
from ctypes import wintypes as W
from collections import Counter
import os

I64=C.c_int64
U64=C.c_uint64
U32=C.c_uint32
PTR=C.c_void_p
SIZE=C.c_size_t


class UString(C.Structure):
    _fields_=[("length",C.c_uint16),("maximum",C.c_uint16),("buffer",PTR)]


class Process(C.Structure):
    _fields_=[("next",U32),("threads",U32),("private_ws",I64),("hard_faults",U32),("high_threads",U32),
              ("cycles",U64),("created",I64),("user",I64),("kernel",I64),("name",UString),
              ("priority",C.c_int32),("pid",PTR),("parent",PTR),("handles",U32),("session",U32),
              ("key",SIZE),("peak_virtual",SIZE),("virtual",SIZE),("page_faults",U32)]
    _fields_ += [(f"mem{i}",SIZE) for i in range(9)]
    _fields_ += [(f"io{i}",I64) for i in range(6)]


class Thread(C.Structure):
    _fields_=[("kernel",I64),("user",I64),("created",I64),("wait_time",U32),("start",PTR),
              ("process",PTR),("tid",PTR),("priority",C.c_int32),("base_priority",C.c_int32),
              ("switches",U32),("state",U32),("wait_reason",U32)]


class Activity:
    """CPU running/ready counts are instantaneous estimates. CPU deltas cover the previous interval."""
    def __init__(self):
        if C.sizeof(Process)!=256 or C.sizeof(Thread)!=80:
            raise RuntimeError("unsupported Windows process/thread layout")
        self.nt=C.WinDLL("ntdll")
        self.nt.NtQuerySystemInformation.argtypes=[U32,PTR,U32,C.POINTER(U32)]
        self.nt.NtQuerySystemInformation.restype=C.c_int32
        self.buf=C.create_string_buffer(2**21)
        self.last_cpu={}

    def sample(self,members,root,sti=False):
        needed=U32()
        while True:
            status=self.nt.NtQuerySystemInformation(5,self.buf,len(self.buf),C.byref(needed))
            if status==0:break
            if (status&0xffffffff)!=0xc0000004:
                raise OSError(f"NtQuerySystemInformation returned {status&0xffffffff:#x}")
            self.buf=C.create_string_buffer(max(len(self.buf)*2,needed.value+65536))
        procs={};pos=0
        while pos+C.sizeof(Process)<=needed.value:
            p=Process.from_buffer(self.buf,pos)
            if p.pid in members:
                name=C.wstring_at(p.name.buffer,p.name.length//2).lower() if p.name.buffer else ""
                states=Counter()
                thread_start=pos+C.sizeof(Process)
                end=thread_start+p.threads*C.sizeof(Thread)
                if end>pos+(p.next or needed.value-pos):raise ValueError("invalid Windows thread snapshot")
                for i in range(p.threads):
                    t=Thread.from_buffer(self.buf,thread_start+i*C.sizeof(Thread))
                    states[t.state]+=1
                procs[p.pid]=(name,p.parent,p.kernel+p.user,p.created,states)
            if not p.next:break
            pos+=p.next
        def owner(pid,kind):
            selected=None;visited=set()
            while pid!=root and pid in procs and pid not in visited:
                visited.add(pid)
                name,parent,*_=procs[pid]
                if name==kind:selected=pid
                pid=parent
            return selected
        result={}
        for prefix,kind in [("worker","test-server.exe"),("job","slang-test.exe" if sti else "test-server.exe")]:
            groups={};running_threads=0
            for pid,(name,parent,cpu,created,states) in procs.items():
                group=owner(pid,kind)
                if group is None:continue
                g=groups.setdefault(group,[0,0,0])
                g[0]+=states[2]  # Windows KTHREAD Running
                g[1]+=states[1]+states[3]+states[7]  # Ready, Standby, DeferredReady
                previous=self.last_cpu.get((pid,created))
                if previous is not None:g[2]+=max(0,cpu-previous)
                running_threads+=states[2]
            result.update({prefix+"_live":len(groups), prefix+"_running":sum(g[0]>0 for g in groups.values()),
                           prefix+"_ready_or_running":sum(g[0]+g[1]>0 for g in groups.values()),
                           prefix+"_cpu_active_interval":sum(g[2]>=10_000 for g in groups.values()),
                           prefix+"_running_threads":running_threads})
        self.last_cpu={(pid,v[3]):v[2] for pid,v in procs.items()}
        result["tree_running_threads"]=sum(p[4][2] for p in procs.values())
        return result
