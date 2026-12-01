"""Build a trial-only C++ coordinator with a shared per-case GPU cap using pinned stock libraries."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

HERE=Path(__file__).resolve().parent

def overlay(source,out):
    body=(source/"tools/slang-test/slang-test-main.cpp").read_text(encoding="utf-8-sig")
    patches=[
        ("#include <thread>", '#include <thread>\n#include "native_gpu_limit.h"'),
        ("TestReporter::TestScope scope(context->getTestReporter(), testName);\n\n            TestResult testResult",
         "TestReporter::TestScope scope(context->getTestReporter(), testName);\n            trial_limit::Permit permit(testName.getBuffer(), requirements.usedRenderApiFlags);\n\n            TestResult testResult"),
        ("auto reporter = context->getTestReporter();\n        TestOptions options = testOptions;\n        options.command = test.command;",
         "trial_limit::Permit permit(test.command.getBuffer(), test.usedApis);\n        auto reporter = context->getTestReporter();\n        TestOptions options = testOptions;\n        options.command = test.command;")]
    for before,after in patches:
        if body.count(before)!=1:raise RuntimeError("source anchor changed: "+before)
        body=body.replace(before,after)
    (out/"slang-test-main.cpp").write_text(body,encoding="utf-8")
    shutil.copyfile(HERE/"native_gpu_limit.h",out/"native_gpu_limit.h")


CMAKE=r'''cmake_minimum_required(VERSION 3.24)
project(slang_trial_capped_cpp LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_MSVC_RUNTIME_LIBRARY MultiThreaded)
# The pinned core.lib calls mi_malloc/mi_free. Use Slang's own mimalloc submodule.
set(MI_OVERRIDE OFF)
set(MI_BUILD_SHARED OFF)
set(MI_BUILD_STATIC ON)
set(MI_BUILD_OBJECT OFF)
set(MI_BUILD_TESTS OFF)
set(MI_INSTALL_TOPLEVEL OFF)
add_subdirectory("${SOURCE}/external/mimalloc" mimalloc EXCLUDE_FROM_ALL)
if(SLANG_RHI_AGILITY_SDK_VERSION)
    set(SLANG_RHI_ENABLE_AGILITY_SDK ON)
endif()
configure_file("${SOURCE}/external/slang-rhi/include/slang-rhi-config.h.in" "${CMAKE_BINARY_DIR}/slang-rhi-config.h")
file(GLOB test_sources "${SOURCE}/tools/slang-test/*.cpp")
list(REMOVE_ITEM test_sources "${SOURCE}/tools/slang-test/slang-test-main.cpp")
set(spv "${SOURCE}/tools/spvdb/lib")
add_executable(slang-test-capped slang-test-main.cpp ${test_sources}
    "${spv}/parser/parser.cpp" "${spv}/module/module.cpp" "${spv}/interpreter/interpreter.cpp"
    "${spv}/interpreter/glsl_std_450.cpp" "${spv}/interpreter/image_sampler.cpp" "${spv}/api/spvdb.cpp")
target_include_directories(slang-test-capped PRIVATE "${CMAKE_BINARY_DIR}" "${SOURCE}" "${SOURCE}/include" "${SOURCE}/source"
    "${SOURCE}/tools" "${SOURCE}/tools/slang-test" "${SOURCE}/prelude" "${spv}" "${DIST}/../include"
    "${SOURCE}/external/unordered_dense/include" "${SOURCE}/external/spirv-headers/include"
    "${SOURCE}/external/nlohmann-json/include" "${SOURCE}/external/stb" "${SOURCE}/external/slang-rhi/include")
target_compile_definitions(slang-test-capped PRIVATE SLANG_ENABLE_MIMALLOC=1 SLANG_ENABLE_SPVDB=1 SPVDB_SKIP_STB_IMAGE_IMPL=1 NOMINMAX WIN32_LEAN_AND_MEAN
    _CRT_SECURE_NO_WARNINGS)
target_compile_options(slang-test-capped PRIVATE /bigobj /Zc:__cplusplus /utf-8)
target_link_directories(slang-test-capped PRIVATE "${DIST}/../lib")
target_link_libraries(slang-test-capped PRIVATE compiler-core core slang mimalloc-static
    advapi32 user32 psapi dbghelp ws2_32 ole32 oleaut32 shlwapi shell32 bcrypt version)
'''

def clone_layout(dist,out):
    # Native DLL and executable lookup uses the coordinator's directory. Keep the stock runner
    # at its usual name for native meta-tests and place the capped coordinator alongside it.
    dest=out/"Release"
    for base,dirs,files in os.walk(dist.parent):
        rel=Path(base).relative_to(dist.parent)
        d=dest/rel;d.mkdir(parents=True,exist_ok=True)
        for name in files:
            path=d/name
            if not path.exists():os.link(Path(base)/name,path)
    return dest/"bin"

def agility_version(exe):
    # Map the reference image without loading its dependencies or executing its entry point.
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.LoadLibraryExW.argtypes=[ctypes.c_wchar_p,ctypes.c_void_p,ctypes.c_ulong]
    k.LoadLibraryExW.restype=ctypes.c_void_p
    k.GetProcAddress.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
    k.GetProcAddress.restype=ctypes.c_void_p
    k.FreeLibrary.argtypes=[ctypes.c_void_p]
    h=k.LoadLibraryExW(str(exe),None,1)
    if not h:raise ctypes.WinError(ctypes.get_last_error())
    try:
        address=k.GetProcAddress(h,b"D3D12SDKVersion")
        return ctypes.c_uint32.from_address(address).value if address else 0
    finally:k.FreeLibrary(h)


def main(source,dist,out):
    source,dist,out=(p.resolve() for p in (source,dist,out))
    out.mkdir(parents=True,exist_ok=True)
    overlay(source,out)
    (out/"CMakeLists.txt").write_text(CMAKE)
    vswhere=Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio/Installer/vswhere.exe"
    vs=Path(subprocess.check_output([vswhere,"-latest","-products","*","-property","installationPath"],text=True).strip())
    script=vs/"Common7/Tools/VsDevCmd.bat"
    # This cmd file contains only the generated temporary build and its four local paths.
    script_text=f'@echo off\ncall "{script}" -arch=x64 -host_arch=x64 >nul\nif errorlevel 1 exit /b 1\n'
    cmd=["cmake","-G","Ninja","-S",str(out),"-B",str(out/"obj"),
         "-DCMAKE_BUILD_TYPE=Release","-DSOURCE="+source.as_posix(),"-DDIST="+dist.as_posix(),
         "-DSLANG_RHI_AGILITY_SDK_VERSION="+str(agility_version(dist/"slang-test.exe"))]
    script_text+=subprocess.list2cmdline(cmd)+"\nif errorlevel 1 exit /b 1\n"
    script_text+=subprocess.list2cmdline(["cmake","--build",str(out/"obj"),"--parallel","8"])+"\n"
    bat=out/"build.cmd";bat.write_text(script_text)
    subprocess.run([os.environ["COMSPEC"],"/d","/c",str(bat)],check=True)
    destination=clone_layout(dist,out)/"slang-test-capped.exe"
    shutil.copyfile(out/"obj"/"slang-test-capped.exe",destination)
    inputs=[destination,dist/"slang-test.exe",dist/"test-server.exe",source/"tools/slang-test/slang-test-main.cpp",
            out/"slang-test-main.cpp",out/"native_gpu_limit.h",out/"CMakeLists.txt"]
    (out/"build-inputs.json").write_text(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("source","dist","out"):p.add_argument(arg,type=Path)
    a=p.parse_args()
    from host_lock import local_experiment
    with local_experiment():main(a.source,a.dist,a.out)
