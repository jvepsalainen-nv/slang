"""Sample process/thread, storage and per-process GPU engine counters outside the runner job."""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import re
import sys
import time


class Value(C.Structure):
    _fields_ = [("status", W.DWORD), ("number", C.c_double)]


class Item(C.Structure):
    _fields_ = [("name", W.LPWSTR), ("value", Value)]


class Counters:
    def __init__(self):
        self.api = C.WinDLL("pdh")
        self.query = W.HANDLE()
        self.counters = {}
        self.check(self.api.PdhOpenQueryW(None, 0, C.byref(self.query)))
        paths = {"gpu": r"\GPU Engine(*)\Utilization Percentage"}
        for label, counter in [("read_Bps","Disk Read Bytes/sec"),("write_Bps","Disk Write Bytes/sec"),
                               ("read_s","Avg. Disk sec/Read"),("write_s","Avg. Disk sec/Write"),
                               ("queue","Avg. Disk Queue Length")]:
            paths[label] = r"\PhysicalDisk(*)" + "\\" + counter
        for key,path in paths.items():
            handle = W.HANDLE()
            self.check(self.api.PdhAddEnglishCounterW(self.query, path, 0, C.byref(handle)))
            self.counters[key] = handle

    @staticmethod
    def check(code):
        if code:
            raise OSError(f"PDH status {code & 0xffffffff:#x}")

    def sample(self, pids):
        self.check(self.api.PdhCollectQueryData(self.query))
        row = {}
        for key, handle in self.counters.items():
            size, count = W.DWORD(), W.DWORD()
            func = self.api.PdhGetFormattedCounterArrayW
            status = func(handle, 0x200, C.byref(size), C.byref(count), None) & 0xffffffff
            if status != 0x800007d2:  # PDH_MORE_DATA
                row[key] = {"status": status}
                continue
            buf = C.create_string_buffer(size.value)
            status = func(handle, 0x200, C.byref(size), C.byref(count), buf) & 0xffffffff
            if status:
                row[key] = {"status": status}
                continue
            values = {}
            valid = 0
            for item in (Item * count.value).from_buffer(buf):
                if item.value.status not in (0,1):
                    continue
                valid += 1
                name = item.name
                if key == "gpu":
                    match = re.match(r"pid_(\d+)_",name)
                    if match and int(match[1]) in pids:
                        values[name] = item.value.number
                elif "C:" in name.split():
                    values[name] = item.value.number
            row[key] = dict(valid=valid, values=values)
        return row

    def close(self):
        self.api.PdhCloseQuery(self.query)


def processes(activity, parent):
    from windows_activity import Process, Thread, U32
    needed = U32()
    while True:
        rc = activity.nt.NtQuerySystemInformation(5,activity.buf,len(activity.buf),C.byref(needed))
        if rc == 0:
            break
        if rc & 0xffffffff != 0xc0000004:
            raise OSError(hex(rc & 0xffffffff))
        activity.buf = C.create_string_buffer(max(needed.value+65536,2*len(activity.buf)))
    entries = {}
    pos = 0
    roots = set()
    while True:
        p = Process.from_buffer(activity.buf,pos)
        entries[p.pid] = (p,pos)
        if p.parent == parent and p.name.buffer and C.wstring_at(p.name.buffer,p.name.length//2).lower()=="slang-test-cpp.exe":
            roots.add(p.pid)
        if not p.next:
            break
        pos += p.next
    selected = roots
    while True:
        children = {pid for pid,(p,_) in entries.items() if p.parent in selected}
        if children <= selected:
            break
        selected = selected | children
    result = {}
    for pid in selected:
        p,pos = entries[pid]
        assert pos+C.sizeof(Process)+p.threads*C.sizeof(Thread) <= pos+(p.next or needed.value-pos)
        threads = (Thread*p.threads).from_buffer(activity.buf,pos+C.sizeof(Process))
        main = min(threads,key=lambda t:t.created) if threads else None
        result[pid] = dict(parent=p.parent,name=C.wstring_at(p.name.buffer,p.name.length//2),
                           created=p.created,cpu100ns=p.kernel+p.user,read_bytes=p.io3,write_bytes=p.io4,
                           hard_faults=p.hard_faults,main_tid=main.tid if main else None,
                           state=main.state if main else None,reason=main.wait_reason if main and main.state==5 else None)
    return result


def collect(parent, output, stop):
    from windows_activity import Activity
    from windows_telemetry import Telemetry
    activity, counters, nvml = Activity(), Counters(), Telemetry()
    try:
        with output.open("x", encoding="utf-8",buffering=1) as stream:
            while not stop.exists():
                begin = time.time_ns()
                tree = processes(activity,parent)
                stamp = time.time_ns()
                io = counters.sample(tree)
                nv = nvml.sample()["nvidia"]
                stream.write(json.dumps(dict(begin_ns=begin,process_ns=stamp,end_ns=time.time_ns(),
                                             tree=tree,counters=io,nvidia=nv))+"\n")
                time.sleep(.15)
    finally:
        counters.close()
        nvml.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("parent",type=int)
    for name in ("output","stop","harness"):
        p.add_argument(name,type=Path)
    a = p.parse_args()
    sys.path.append(str(a.harness))
    collect(a.parent,a.output,a.stop)
