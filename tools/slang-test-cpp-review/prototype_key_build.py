"""Build the standalone native coordinator on the full-suite device-order trial's pinned source."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from archive_evidence import digest
from replay_trial_review import read, save
from stock_port_build import PROJECT
from tot_key_build import PIN, git

PROTOTYPE = "0b27208bfd770eead54add4a51d0a0b79af1068d"


def prepare(root, upstream_trial, stage):
    tree = root / "src"
    if (root / "source.json").exists():
        return
    root.mkdir(exist_ok=True, parents=True)
    if git(upstream_trial / "upstream", "rev-parse", "HEAD") != PIN:
        raise ValueError("Unexpected upstream source revision")
    stage(upstream_trial / "upstream", tree)
    modified = read(upstream_trial / "port/applied.json")["sources"]
    for name, fingerprint in modified.items():
        src = upstream_trial / "port/src" / name
        if digest(src) != fingerprint:
            raise ValueError(f"Different source in the port fixture: {name}")
        out = tree / name
        out.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(src, out)
    # Verify the coordinator sources against the published independent prototype.
    # coordinator.cpp contains exactly the existing opt-in file ordering hook.
    directory = "tools/slang-test-cpp"
    sources = [p for p in (tree / directory).iterdir() if p.suffix in (".h", ".cpp")]
    tracked = git(PROJECT, "ls-tree", "--name-only", f"{PROTOTYPE}:{directory}").splitlines()
    if {p.name for p in sources} != {name for name in tracked if Path(name).suffix in (".h", ".cpp")}:
        raise ValueError("The staged standalone source set differs from the published coordinator")
    for src in sources:
        rel = src.relative_to(tree).as_posix()
        before = git(PROJECT, "show", f"{PROTOTYPE}:{rel}")
        after = src.read_text(encoding="utf-8").strip()
        if src.name == "coordinator.cpp":
            after = "\n".join(line for line in after.splitlines()
                              if '#include "../slang-test/device-order.h"' not in line and "DeviceOrder::apply(" not in line)
        if before != after:
            raise ValueError(f"Standalone production source differs in {rel}")
    cmake = tree / "tools/CMakeLists.txt"
    published = git(PROJECT, "show", f"{PROTOTYPE}:tools/CMakeLists.txt")
    first = '        slang_add_target(\n            slang-test-cpp\n'
    end = '        target_include_directories(slang-test-cpp PRIVATE "${slang_SOURCE_DIR}/external/nlohmann-json/include")'
    block = published[published.index(first):published.index(end)+len(end)]
    text = cmake.read_text(encoding="utf-8")
    anchor = '            target_include_directories(slang-test PRIVATE "${slang_SOURCE_DIR}/external/nlohmann-json/include")\n        endif()'
    if text.count(anchor) != 1 or block in text:
        raise ValueError("Unexpected standalone CMake insertion point")
    cmake.write_text(text.replace(anchor, anchor+"\n"+block), encoding="utf-8")
    save(root / "source.json", dict(upstream=PIN, prototype=PROTOTYPE, applied=modified,
         cmake_sha256=digest(cmake), history_sha256=digest(upstream_trial/"history.json"),
         file_manifest_sha256=digest(upstream_trial/"manifest.tsv")))


def build(root, upstream_trial, label, targets):
    cmd = root / f"build-{label}.cmd"
    base = (upstream_trial/"port/build.cmd").read_text(encoding="utf-8")
    lines = []
    for line in base.splitlines():
        if line.startswith("cmake --build "):
            line = subprocess.list2cmdline(["cmake", "--build", root/"obj", "--parallel", "12", "--target", *targets])
        elif line.startswith("cmake -G "):
            line = line.replace(str(upstream_trial/"src"),str(root/"src")).replace(str(upstream_trial/"obj"),str(root/"obj"))
        lines.append(line)
    cmd.write_text("\n".join(lines)+"\n", encoding="utf-8")
    with (root/f"build-{label}.log").open("w") as log:
        subprocess.run([os.environ["COMSPEC"],"/d","/c",str(cmd)],stdout=log,stderr=subprocess.STDOUT,check=True)
    binary=root/"obj/Release/bin/slang-test-cpp.exe"
    if not binary.is_file():
        raise ValueError("Independent binary missing")
    print("Built standalone runner", label, digest(binary), flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","upstream_trial","harness"):
        p.add_argument(name,type=lambda s:Path(s).resolve())
    args=p.parse_args()
    sys.path.insert(0,str(args.harness))
    from host_lock import local_experiment
    from stage import stage
    with local_experiment():
        prepare(args.root,args.upstream_trial,stage)
        build(args.root,args.upstream_trial,"standalone",["slang-test-cpp"])
