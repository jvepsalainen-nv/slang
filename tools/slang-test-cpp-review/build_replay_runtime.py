"""Build the corrected recorder on pinned Windows sources and stage it with a private runner SDK."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from measure import BASE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "harness", "bin", "out"):
        parser.add_argument("--" + key, required=True, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness))
    from build_native_limit import clone_layout
    from host_lock import local_experiment
    from stage import stage
    here = Path(__file__).resolve().parents[2]
    with local_experiment():
        revision = subprocess.check_output(["git", "-C", str(args.source), "rev-parse", "HEAD"], text=True).strip()
        if revision != BASE or not (args.bin/"slang-test-cpp.exe").is_file():
            raise ValueError("Supply the pinned fixture and a Release bin directory containing both coordinators")
        args.out.mkdir(parents=True, exist_ok=False)
        source = args.out / "src"
        native = args.out / "native"
        stage(args.source, source)
        recorder = Path("source/slang-record-replay/replay-context.cpp")
        shutil.copyfile(here/recorder, source/recorder)
        vswhere = Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio/Installer/vswhere.exe"
        vs = Path(subprocess.check_output([vswhere, "-latest", "-products", "*", "-property", "installationPath"],
                                          text=True).strip())
        config = ["cmake", "-G", "Ninja", "-S", str(source), "-B", str(native), "-DCMAKE_BUILD_TYPE=Release",
                  "-DSLANG_VERSION_FULL=2026.23-7-g78370650", "-DSLANG_VERSION_NUMERIC=2026.23",
                  "-DSLANG_STANDARD_MODULE_DIR_NAME=slang-standard-module-2026.23",
                  "-DSLANG_STANDARD_MODULE_INSTALL_DIR=bin/slang-standard-module-2026.23",
                  "-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded", "-DSLANG_ENABLE_RECORD_REPLAY=ON"]
        config.extend("-D" + key + "=OFF" for key in
                      ("SLANG_ENABLE_TESTS", "SLANG_ENABLE_EXAMPLES", "SLANG_ENABLE_GFX", "SLANG_ENABLE_SLANG_RHI",
                       "SLANG_ENABLE_SLANG_GLSLANG", "SLANG_ENABLE_REPLAYER", "SLANG_ENABLE_OPTIX", "SLANG_ENABLE_CUDA",
                       "SLANG_ENABLE_SLANG_PROXY", "SLANG_ENABLE_SPLIT_DEBUG_INFO"))
        config.append("-DSLANG_SLANG_LLVM_FLAVOR=DISABLE")
        compile_cmd = ["cmake", "--build", str(native), "--target", "slang", "--parallel", "12"]
        script = args.out / "compile.cmd"
        script.write_text("@echo off\n" + f'call "{vs}/Common7/Tools/VsDevCmd.bat" -arch=x64 -host_arch=x64 >nul\n'
                          + "if errorlevel 1 exit /b 1\n" + subprocess.list2cmdline(config) + "\n"
                          + "if errorlevel 1 exit /b 1\n" + subprocess.list2cmdline(compile_cmd) + "\n")
        with (args.out/"compile.log").open("w") as log:
            subprocess.run([os.environ["COMSPEC"], "/d", "/c", str(script)], stdout=log,
                           stderr=subprocess.STDOUT, check=True)
        runtime = clone_layout(args.bin, args.out/"matched")
        part = runtime / "slang-compiler.dll.part"
        shutil.copyfile(native/"Release/bin/slang-compiler.dll", part)
        part.replace(runtime/"slang-compiler.dll")


if __name__ == "__main__":
    main()
