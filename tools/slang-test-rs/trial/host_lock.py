"""Serialize entire Windows trial experiments, including staging, across independent launchers."""
from contextlib import contextmanager
import ctypes as C
from ctypes import wintypes as W
import os


@contextmanager
def local_experiment():
    if os.name!="nt":
        yield
        return
    k=C.WinDLL("kernel32",use_last_error=True)
    k.CreateMutexW.argtypes=[C.c_void_p,W.BOOL,W.LPCWSTR]
    k.CreateMutexW.restype=W.HANDLE
    handle=W.HANDLE(k.CreateMutexW(None,False,"Local\\SlangRustTrialWorkstationMeasurements"))
    if not handle:raise C.WinError(C.get_last_error())
    owned=False
    try:
        # Windows releases the named mutex on process exit, including an interrupted experiment.
        result=k.WaitForSingleObject(handle,0xffffffff)
        if result not in (0,0x80):raise C.WinError(C.get_last_error())
        owned=True
        yield
    finally:
        if owned:k.ReleaseMutex(handle)
        k.CloseHandle(handle)
