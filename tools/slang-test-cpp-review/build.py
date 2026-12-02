"""Build the local trial against the same Release SDK as the frozen stock runner."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bin", "external", "harness", "out"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.harness))
    from build_native_limit import agility_version, clone_layout
    from host_lock import local_experiment
    here = Path(__file__).resolve().parents[1] / "slang-test-cpp"
    with local_experiment():
        args.out.mkdir(parents=True, exist_ok=True)
        vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
        vs = subprocess.check_output([vswhere, "-latest", "-products", "*", "-property",
                                      "installationPath"], text=True).strip()
        env_script = Path(vs) / "Common7/Tools/VsDevCmd.bat"
        commands = [
            ["cmake", "-G", "Ninja", "-S", str(here), "-B", str(args.out / "obj"),
             "-DCMAKE_BUILD_TYPE=Release", "-DDIST=" + args.bin.as_posix(),
             "-DEXTERNAL=" + args.external.as_posix(), "-DSLANG_RHI_AGILITY_SDK_VERSION=" +
             str(agility_version(args.bin / "slang-test.exe"))],
            ["cmake", "--build", str(args.out / "obj"), "--parallel", "8"],
        ]
        script = args.out / "build.cmd"
        script.write_text("@echo off\n" + f'call "{env_script}" -arch=x64 -host_arch=x64 >nul\n'
                          + "if errorlevel 1 exit /b 1\n" + "\nif errorlevel 1 exit /b 1\n".join(
                              subprocess.list2cmdline(cmd) for cmd in commands))
        subprocess.run([os.environ["COMSPEC"], "/d", "/c", str(script)], check=True)
        runtime = clone_layout(args.bin, args.out)
        # A cloned SDK can already contain a hard-linked candidate. Replace only
        # this layout's directory entry when installing the newly built program.
        for name in ("slang-test-cpp.exe", "test-server.exe"):
            part = runtime / (name + ".part")
            shutil.copyfile(args.out / "obj" / name, part)
            part.replace(runtime / name)


if __name__ == "__main__":
    main()
