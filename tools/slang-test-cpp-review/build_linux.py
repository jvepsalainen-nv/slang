"""Link the Linux prototype with the provisioned Slang Release SDK and its native static libraries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "external", "release", "sdk", "out"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    a = parser.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    src = a.out / "src"
    # Compile on the native ext4 filesystem. The checkout and frozen SDK are inputs.
    for rel in ("include", "source", "tools/slang-test", "tools/slang-test-cpp", "tools/unit-test",
                "tools/render-test", "tools/spvdb/lib", "prelude"):
        shutil.copytree(a.source / rel, src / rel, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("review", "*.pyc", "__pycache__"))
    for rel in ("unordered_dense/include", "spirv-headers/include", "nlohmann-json/include",
                "stb", "slang-rhi/include"):
        shutil.copytree(a.external / rel, src / "external" / rel, dirs_exist_ok=True)
    inc = src / "external/slang-rhi/include/slang-rhi-config.h.in"
    (a.out / "slang-rhi-config.h").write_text("\n".join(
        "#define " + l.split()[1] + " 0" if l.startswith("#cmakedefine01")
        else l.replace("${SLANG_RHI_AGILITY_SDK_VERSION}", "0").replace("${SLANG_RHI_OPTIX_VERSIONS_X}", "")
        for l in inc.read_text().splitlines()) + "\n")
    sdk = a.sdk / "usr"
    gcc = sdk / "lib/gcc/x86_64-linux-gnu/15"
    lib = sdk / "lib/x86_64-linux-gnu"
    env = dict(os.environ, PATH=f"{sdk}/bin:" + os.environ["PATH"],
               LIBRARY_PATH=f"{lib}:{gcc}", LD_LIBRARY_PATH=str(lib),
               CPLUS_INCLUDE_PATH=f"{sdk}/include/c++/15:{sdk}/include/x86_64-linux-gnu/c++/15:{sdk}/include/x86_64-linux-gnu:{sdk}/include")
    spv = src / "tools/spvdb/lib"
    include = [a.out, src, src / "include", src / "source", src / "tools", src / "prelude",
               spv, a.release / "include", src / "external/stb", src / "external/unordered_dense/include",
               src / "external/spirv-headers/include", src / "external/nlohmann-json/include",
               src / "external/slang-rhi/include"]
    flags = ["-std=c++20", "-O2", "-DNDEBUG", "-pthread", "-DSLANG_ENABLE_SPVDB=1",
             "-DSPVDB_SKIP_STB_IMAGE_IMPL=1", "-DSLANG_CPP_TRIAL=1", "-fPIC",
             *["-I" + str(p) for p in include]]
    sources = [*sorted((src / "tools/slang-test").glob("*.cpp")),
               *sorted((src / "tools/slang-test-cpp").glob("*.cpp")),
               *[spv / p for p in ("parser/parser.cpp", "module/module.cpp", "interpreter/interpreter.cpp",
                                   "interpreter/glsl_std_450.cpp", "interpreter/image_sampler.cpp", "api/spvdb.cpp")]]
    obj = a.out / "obj"
    obj.mkdir(exist_ok=True)
    def compile(source):
        output = obj / (str(source.relative_to(src)).replace("/", "_") + ".o")
        subprocess.run(["g++", *flags, "-c", str(source), "-o", str(output)], env=env, check=True)
        return str(output)
    with ThreadPoolExecutor(max_workers=4) as workers:
        objects = list(workers.map(compile, sources))
    dist = a.out / "Release"
    dist.mkdir(exist_ok=True)
    runtime = dist / "bin"
    runtime.mkdir(exist_ok=True)
    for folder in ("lib", "include"):
        link = dist / folder
        if not link.exists():
            link.symlink_to(a.release / folder, target_is_directory=True)
    for file in (a.release / "bin").iterdir():
        if file.name == "slang-test-cpp":
            continue
        link = runtime / file.name
        if not link.exists():
            link.symlink_to(file)
    subprocess.run(["g++", "-pthread", *objects, "-B" + str(lib), "-B" + str(gcc),
                    "-L" + str(a.release / "lib"), "-Wl,-rpath,$ORIGIN/../lib",
                    "-lcompiler-core", "-lcore", "-lslang", "-ldl", "-o", str(runtime / "slang-test-cpp.part")],
                   env=env, check=True)
    (runtime / "slang-test-cpp.part").replace(runtime / "slang-test-cpp")

if __name__ == "__main__":
    main()
