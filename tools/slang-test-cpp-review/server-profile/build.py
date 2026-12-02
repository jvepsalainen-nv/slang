"""Build the diagnostic native server into a private SDK layout with the frozen coordinators."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(args):
    from build_native_limit import agility_version, clone_layout
    here = Path(__file__).resolve().parent
    repo = here.parents[2]
    args.out.mkdir(parents=True, exist_ok=True)
    overlay = args.out / "overlay"
    for rel in ("tools/test-server/test-server-main.cpp", "source/compiler-core/slang-json-rpc-connection.cpp",
                "source/core/slang-http.cpp"):
        path = overlay / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.check_output(["git","-C",str(repo),"show","783706505:"+rel]))
    subprocess.run(["git","apply","--no-index","--whitespace=nowarn",str(here/"profile.patch")],cwd=overlay,check=True)
    if args.wake_variant:
        subprocess.run(["git","apply","--no-index","--whitespace=nowarn",str(here/"wake.patch")],cwd=overlay,check=True)
    if args.trace_input_waits:
        if not args.wake_variant:
            raise ValueError("Input wait tracing requires the wake variant")
        subprocess.run(["git","apply","--no-index","--whitespace=nowarn",str(here/"input-wait.patch")],cwd=overlay,check=True)
    if args.cuda_activity:
        # Flush while the server is alive. Windows loader-lock teardown is too late.
        server = overlay / "tools/test-server/test-server-main.cpp"
        text = server.read_text()
        anchor = "    SLANG_RETURN_ON_FAIL(server.execute());"
        assert text.count(anchor) == 1
        hook = """
    if (std::getenv("SLANG_TRIAL_CUPTI_DIR"))
        if (auto dll = GetModuleHandleW(L"cuda-activity.dll"))
            if (auto flush = GetProcAddress(dll, "FlushTrialCudaActivity"))
                reinterpret_cast<void (*)()>(flush)();
"""
        server.write_text(text.replace(anchor,anchor+hook))
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output([vswhere,"-latest","-products","*","-property","installationPath"],text=True).strip()
    commands = [
        ["cmake","-G","Ninja","-S",str(here),"-B",str(args.out/"obj"),"-DCMAKE_BUILD_TYPE=Release",
         "-DTRACE_INPUT_WAITS="+("ON" if args.trace_input_waits else "OFF"),
         "-DWAKE_VARIANT="+("ON" if args.wake_variant else "OFF"),"-DOVERLAY="+overlay.as_posix(),"-DDIST="+args.bin.as_posix(),"-DEXTERNAL="+args.external.as_posix(),
         "-DSLANG_RHI_AGILITY_SDK_VERSION="+str(agility_version(args.bin/"test-server.exe"))],
        ["cmake","--build",str(args.out/"obj"),"--target","test-server-profile","--parallel","4"]]
    script = args.out/"build.cmd"
    script.write_text("@echo off\n"+f'call "{vs}/Common7/Tools/VsDevCmd.bat" -arch=x64 -host_arch=x64 >nul\n'
                      +"if errorlevel 1 exit /b 1\n"+"\nif errorlevel 1 exit /b 1\n".join(subprocess.list2cmdline(cmd) for cmd in commands))
    subprocess.run([os.environ["COMSPEC"],"/d","/c",str(script)],check=True)
    original = digest(args.bin/"test-server.exe")
    runtime = clone_layout(args.bin,args.out)
    # The clone uses hard links. Replacing the directory entry keeps the original Release
    # executable and every benchmark arm's frozen native server byte-for-byte intact.
    staging = runtime/"test-server-profile.part"
    shutil.copyfile(args.out/"obj/test-server-profile.exe",staging)
    staging.replace(runtime/"test-server.exe")
    candidate = runtime/"slang-test-cpp.exe"
    if not candidate.exists():
        os.link(args.candidate,candidate)
    assert digest(candidate)==digest(args.candidate) and digest(args.bin/"test-server.exe")==original
    fixture = args.out/"manifest-control"
    (fixture/"tests").mkdir(parents=True,exist_ok=True)
    for name in ("slang-test.exe","slang-test-cpp.exe"):
        with (fixture/(name+".log")).open("wb") as stream:
            subprocess.run([runtime/name,"-use-test-server","-server-count","1","-skip-api-detection",
                            "-disable-retries","slang-unit-test-tool/embeddedAppManifestDeclaresLongPathAware.internal"],
                           cwd=fixture,stdout=stream,stderr=subprocess.STDOUT,check=True,timeout=45)
    evidence = dict(manifest_controls=["stock","prototype"],original_sha256=original,profile_sha256=digest(runtime/"test-server.exe"),
                    stock_sha256=digest(runtime/"slang-test.exe"),candidate_sha256=digest(candidate),
                    cuda_activity_flush=args.cuda_activity, wake_variant=args.wake_variant, wake_patch_sha256=digest(here/"wake.patch"),
                    patch_sha256=digest(here/"profile.patch"),probe_sha256=digest(here/"probe.h"))
    if args.trace_input_waits:
        evidence["input_wait_sources"] = {name:digest(here/name) for name in
                                          ("input-wait.patch","input-wait.h","wake-input.h")}
    (args.out/"build.json").write_text(json.dumps(evidence,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("bin","external","candidate","out","harness"):
        p.add_argument("--"+name,type=lambda s:Path(s).resolve(),required=True)
    p.add_argument("--wake-variant",action="store_true")
    p.add_argument("--trace-input-waits",action="store_true")
    p.add_argument("--cuda-activity",action="store_true")
    args=p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        build(args)
