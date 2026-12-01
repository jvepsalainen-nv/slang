"""Sample host NVIDIA and memory counters outside the measured Windows Job Object."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path


class Utilization(C.Structure):
    _fields_=[("gpu",C.c_uint),("memory",C.c_uint)]


class GPUBytes(C.Structure):
    _fields_=[("total",C.c_uint64),("free",C.c_uint64),("used",C.c_uint64)]


class HostMemory(C.Structure):
    _fields_=[("length",W.DWORD),("load",W.DWORD),("total",C.c_uint64),("available",C.c_uint64),
              ("page_total",C.c_uint64),("page_available",C.c_uint64),("virtual_total",C.c_uint64),
              ("virtual_available",C.c_uint64),("extended",C.c_uint64)]


class Telemetry:
    def __init__(self):
        self.k=C.WinDLL("kernel32")
        self.lib=None
        self.devices=[]
        try:
            path=Path(os.environ["SystemRoot"])/"System32"/"nvml.dll"
            lib=C.WinDLL(str(path))
            if lib.nvmlInit_v2()!=0:return
            self.lib=lib
            n=C.c_uint()
            if lib.nvmlDeviceGetCount_v2(C.byref(n))!=0:return
            for i in range(n.value):
                handle=C.c_void_p()
                if lib.nvmlDeviceGetHandleByIndex_v2(i,C.byref(handle))!=0:continue
                name=C.create_string_buffer(128)
                lib.nvmlDeviceGetName(handle,name,len(name))
                self.devices.append((i,name.value.decode(errors="replace"),handle))
        except (OSError,AttributeError):
            return

    def sample(self):
        memory=HostMemory()
        memory.length=C.sizeof(memory)
        row={}
        if self.k.GlobalMemoryStatusEx(C.byref(memory)):
            row["host_available_bytes"]=memory.available
        gpu=[]
        for i,name,handle in self.devices:
            u=Utilization(); m=GPUBytes()
            entry={"index":i,"name":name}
            if self.lib.nvmlDeviceGetUtilizationRates(handle,C.byref(u))==0:
                entry.update(gpu_busy_percent=u.gpu,memory_busy_percent=u.memory)
            if self.lib.nvmlDeviceGetMemoryInfo(handle,C.byref(m))==0:
                entry.update(vram_used_bytes=m.used,vram_total_bytes=m.total)
            gpu.append(entry)
        row["nvidia"]=gpu
        return row

    def close(self):
        if self.lib:self.lib.nvmlShutdown()
