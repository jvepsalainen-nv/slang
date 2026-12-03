"""Build the opt-in GPU placement probe from the four portable stock patches on Windows."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

from archive_evidence import digest
from replay_trial_review import read, save
from stock_port_build import BASE, PATCHES, PROJECT


def build(root, corrected, stage, active_key=False):
    dest = root / "build"
    tree, obj = dest / "src", dest / "obj"
    stock = PROJECT.parent / "slang"
    assert subprocess.check_output(
        ["git", "-C", stock, "rev-parse", "HEAD"], text=True
    ).strip() == BASE
    series = read(PATCHES / "series.json")
    extra = PATCHES.parents[1] / "gpu-worker-placement/placement-and-telemetry.patch"
    patches = [PATCHES / rec["patch"] for rec in series["series"]]
    assert [digest(p) for p in patches] == [r["sha256"] for r in series["series"]]
    patches.append(extra)
    if active_key:
        patches.append(extra.with_name("active-key-only.patch"))
    identities = {p.name: digest(p) for p in patches}
    if not tree.exists():
        stage(stock, tree)
        for patch in patches:
            subprocess.run(["git", "apply", "--no-index", patch], cwd=tree, check=True)
        save(dest / "source.json", dict(base=BASE, patches=identities))
    if read(dest / "source.json") != dict(base=BASE, patches=identities):
        raise ValueError(f"Different source in {tree}")
    prior = (corrected / "Release/build.cmd").read_text().splitlines()
    configure = next(line for line in prior if line.startswith("cmake -G "))
    configure = configure.replace(str(corrected / "Release/src"), str(tree)).replace(
        str(corrected / "Release/obj"), str(obj)
    )
    if str(tree) not in configure or str(obj) not in configure:
        raise ValueError("Pinned build recipe paths do not match")
    cmd = dest / "build.cmd"
    cmd.write_text("\n".join([
        "@echo off", prior[1], "if errorlevel 1 exit /b 1",
        configure + " -DSLANG_ENABLE_EXPERIMENTAL_TEST_SCHEDULER=ON",
        "if errorlevel 1 exit /b 1",
        subprocess.list2cmdline(["cmake", "--build", obj, "--target", "slang-test", "render-test",
                                 "--parallel", "12"]),
        "exit /b %errorlevel%", "",
    ]))
    with (dest / "build.log").open("w") as log:
        subprocess.run([os.environ["COMSPEC"], "/d", "/c", str(cmd)], stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    names = ("slang-test.exe", "render-test-tool.dll")
    save(dest / "binaries.json", {n: digest(obj / "Release/bin" / n) for n in names})
    print("GPU placement experiment build complete", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "corrected", "harness"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    p.add_argument("--active-key", action="store_true",
                   help="build the separate one-entry renderer for the direct key-order control")
    a = p.parse_args()
    sys.path.insert(0, str(a.harness))
    from host_lock import local_experiment
    from stage import stage

    with local_experiment():
        build(a.root, a.corrected, stage, a.active_key)
