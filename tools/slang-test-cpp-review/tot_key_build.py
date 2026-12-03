"""Build pristine upstream, instrumented upstream and the four stock ports from one pinned Release tree."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from archive_evidence import digest
from replay_trial_review import read, save
from stock_port_build import PROJECT, PATCHES
from tot_device_order import CACHE, CPP_HEADER

PIN = "f09b2bbfeff510b91e174abf012431b7acc32970"
UPSTREAM = "https://github.com/shader-slang/slang.git"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def source(root):
    tree = root / "upstream"
    if not tree.exists():
        subprocess.run(["git", "clone", "--shared", "--no-checkout", str(PROJECT), tree], check=True)
        git(tree, "remote", "set-url", "origin", UPSTREAM)
    if git(tree, "rev-parse", "HEAD") != PIN:
        git(tree, "fetch", "--no-tags", "--no-recurse-submodules", "origin", PIN)
        git(tree, "checkout", "--detach", PIN)
    git(tree, "fetch", "--no-recurse-submodules", "origin", "refs/tags/v2026.23*:refs/tags/v2026.23*")
    modules = {}
    for line in git(tree, "ls-tree", "-r", PIN, "--", "external").splitlines():
        meta, name = line.split("\t")
        if not meta.startswith("160000 "):
            continue
        sha = meta.split()[-1]
        path = tree / name
        if not (path / ".git").exists():
            subprocess.run(["git", "clone", "--shared", "--no-checkout", str(PROJECT.parent / "slang" / name), path],
                           check=True)
        if subprocess.run(["git", "-C", path, "cat-file", "-e", sha], capture_output=True).returncode:
            url = git(tree, "config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$")
            key = next(x.split()[0].removesuffix(".path") for x in url.splitlines() if x.split()[1] == name)
            git(path, "fetch", "--no-tags", git(tree, "config", "-f", ".gitmodules", key + ".url"), sha)
        git(path, "checkout", "--quiet", "--detach", sha)
        assert git(path, "rev-parse", "HEAD") == sha
        modules[name] = sha
    version = git(tree, "describe", "--tags", "--match", "v[0-9]*", "--abbrev=8", PIN).removeprefix("v")
    save(root / "source.json", dict(upstream=UPSTREAM, commit=PIN, version=version, modules=modules))


def build(root, variant, stage):
    if (root / variant / "binaries.json").exists() and (root / variant / "sdk-support.json").exists():
        return
    target = root / variant
    tree, obj = root / "src", root / "obj"
    target.mkdir(exist_ok=True, parents=True)
    if not tree.exists():
        stage(root / "upstream", tree)
    if variant != "pristine" and not (target / "applied.json").exists():
        # Stage each transformation against clean inputs, then incrementally rebuild
        # the same object tree. Unchanged compiler and SDK binaries remain identical.
        inputs = target / "src"
        if not inputs.exists():
            stage(root / "upstream", inputs)
        patches = []
        if variant == "port":
            series = read(PATCHES / "series.json")["series"]
            for entry in series:
                p = PATCHES / entry["patch"]
                assert digest(p) == entry["sha256"]
                patches.append(p)
        for p in patches:
            git(inputs, "apply", "--no-index", "--check", str(p))
            git(inputs, "apply", "--no-index", str(p))
        install = Path(__file__).with_name("tot_device_order.py")
        subprocess.run([sys.executable, "-B", install, "install", inputs], check=True)
        paths = {CACHE, "tools/render-test/render-test-main.cpp", "tools/test-server/test-server-main.cpp",
                 "tools/slang-test/device-order.h", "tools/slang-test/slang-test-main.cpp"}
        for patch in patches:
            paths.update(re.findall(r"^diff --git a/\S+ b/(\S+)$", patch.read_text(encoding="utf-8"), re.M))
        for name in sorted(paths):
            output = tree / name
            if not output.is_file() or digest(output) != digest(inputs / name):
                output.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(inputs / name, output)
        save(target / "applied.json", dict(inputs={p.name: digest(p) for p in [*patches,install,CPP_HEADER]},
             sources={name:digest(tree / name) for name in sorted(paths)}))
    version = read(root / "source.json")["version"]
    numeric = re.match(r"[0-9]+(?:\.[0-9]+)+", version)[0]
    sdk = obj / "Release/bin"
    vs = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/18/BuildTools/Common7/Tools/VsDevCmd.bat"
    configure = ["cmake", "-G", "Ninja", "-S", tree, "-B", obj, "-DCMAKE_BUILD_TYPE=Release",
                 "-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded", "-DSLANG_ENABLE_RECORD_REPLAY=ON",
                 "-DSLANG_ENABLE_TESTS=ON", "-DSLANG_ENABLE_GFX=ON", "-DSLANG_ENABLE_EXAMPLES=ON",
                 "-DSLANG_ENABLE_CUDA=ON", "-DSLANG_ENABLE_OPTIX=ON", "-DSLANG_ENABLE_SLANG_GLSLANG=ON",
                 "-DSLANG_SLANG_LLVM_FLAVOR=FETCH_BINARY", "-DSLANG_ENABLE_SPLIT_DEBUG_INFO=OFF",
                 "-DOptiX_ROOT=" + str(tree / "external/optix-dev"),
                 "-DSLANG_VERSION_FULL=" + version, "-DSLANG_VERSION_NUMERIC=" + numeric,
                 "-DSLANG_STANDARD_MODULE_DIR_NAME=slang-standard-module-" + numeric,
                 "-DSLANG_STANDARD_MODULE_INSTALL_DIR=bin/slang-standard-module-" + numeric]
    if variant == "port":
        configure.append("-DSLANG_ENABLE_EXPERIMENTAL_TEST_SCHEDULER=ON")
    cmd = target / "build.cmd"
    cmd.write_text("\n".join(["@echo off", f'call "{vs}" -arch=x64 -host_arch=x64 >nul',
        "if errorlevel 1 exit /b 1", subprocess.list2cmdline(configure), "if errorlevel 1 exit /b 1",
        subprocess.list2cmdline(["cmake", "--build", obj, "--parallel", "12"]), "exit /b %errorlevel%", ""]))
    with (target / "build.log").open("w") as log:
        subprocess.run([os.environ["COMSPEC"], "/d", "/c", str(cmd)], stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    out = target / "Release/bin"
    shutil.copytree(sdk, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.pdb", "*.ilk"))
    required = ("slang-test.exe", "test-server.exe", "slang-unit-test-tool.dll", "render-test-tool.dll",
                "slang-compiler.dll", "slang-llvm.dll", "slang-glslang.dll", "gfx-unit-test-tool.dll")
    for name in required:
        assert (out / name).is_file(), name
    support = {}
    for folder in ("include", "lib"):
        shutil.copytree(sdk.parent / folder, out.parent / folder, dirs_exist_ok=True)
        for path in sorted((out.parent / folder).rglob("*")):
            if path.is_file():
                support[path.relative_to(out.parent).as_posix()] = digest(path)
    if "lib/slang-rt.lib" not in support or not any(name.startswith("include/") for name in support):
        raise ValueError(f"Incomplete SDK support files for {variant}")
    save(target / "sdk-support.json", support)
    save(target / "binaries.json", {f.relative_to(out).as_posix():digest(f) for f in sorted(out.rglob("*")) if f.is_file()})
    print("Built", variant, version, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("harness", type=lambda s: Path(s).resolve())
    p.add_argument("variant", choices=("pristine","stock","port"))
    a = p.parse_args()
    sys.path.insert(0,str(a.harness))
    from host_lock import local_experiment
    from stage import stage
    with local_experiment():
        a.root.mkdir(parents=True, exist_ok=True)
        if not (a.root / "source.json").exists():
            source(a.root)
        build(a.root, a.variant, stage)
