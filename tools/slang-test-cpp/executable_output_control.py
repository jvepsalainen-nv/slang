"""Reproduce the native EXECUTABLE directive's products outside the fixture on Windows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile

from ledger import ledger
from verify_measurements import executable_products


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inspect_image(path):
    image = path.read_bytes()
    pe, = struct.unpack_from("<I",image,0x3c)
    if image[:2] != b"MZ" or image[pe:pe+4] != b"PE\0\0":
        raise ValueError(f"Unrecognized PE image {path}")
    n_sections, timestamp = struct.unpack_from("<HI",image,pe+6)
    optional_size, = struct.unpack_from("<H",image,pe+20)
    first = pe+24+optional_size
    sections = {}
    for i in range(n_sections):
        offset=first+40*i
        name=image[offset:offset+8].rstrip(b"\0").decode("ascii")
        length, start=struct.unpack_from("<II",image,offset+16)
        if start+length>len(image):
            raise ValueError(f"Truncated {name} in {path}")
        sections[name]=sha(image[start:start+length])
    return dict(raw=sha(image),bytes=len(image),coff_timestamp=timestamp,sections=sections,
                without_coff_timestamp=sha(image[:pe+8]+bytes(4)+image[pe+12:]))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("source","runtime","candidate","history","harness","out"):
        parser.add_argument(name,type=lambda p:Path(p).resolve())
    args=parser.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from build_native_limit import clone_layout
    from four_core_trial import performance_cores
    from trial_sampler import measure
    from stage import stage
    with local_experiment():
        args.out.mkdir(parents=True,exist_ok=False)
        products=executable_products(args.source)
        if any(len(sources)!=1 for sources in products.values()):
            raise ValueError("Multiple native EXECUTABLE producers share a basename")
        names=sorted(sources[0] for sources in products.values())
        selection=args.out/"files.txt"
        selection.write_text("\n".join(names)+"\n")
        private=Path(tempfile.mkdtemp(prefix="slang-exe-products-")).resolve()
        fixture=private/"suite"
        runtime=clone_layout(args.runtime,private)
        candidate=runtime/"slang-test-cpp.exe"
        if candidate.exists():
            candidate.unlink()  # Replace only the private layout entry.
        os.link(args.candidate,candidate)
        seeds=private/"original-products"
        seeds.mkdir()
        for name in products:
            path=runtime/name
            if path.exists():
                path.rename(seeds/name)
        mask=sum(1<<n for n in performance_cores(8)[1])
        runs=[]
        for i, runner in enumerate(("stock","prototype","stock")):
            stage(args.source,fixture)
            arm=args.out/f"{i}-{runner}"
            arm.mkdir()
            binary=runtime/"slang-test.exe" if runner=="stock" else candidate
            command=[str(binary),"-use-test-server","-server-count","8","-disable-retries",
                     "-include-list",str(selection)]
            if runner=="prototype":
                command+=["--cpp-schedule","history","--cpp-history",str(args.history),
                          "--cpp-events",str(arm/"events.jsonl")]
            if any((runtime/name).exists() for name in products):
                raise ValueError("An old executable could satisfy the control")
            measure(fixture,arm/"run",command,affinity=mask,deadline_s=180)
            cases=ledger(arm)
            run=json.loads((arm/"run.json").read_bytes())
            expected={name+" (cpu)" for name in names}
            if (set(cases)!=expected or run["exit_code"] or run["remaining_after_cleanup"] or
                any(r["first"]!="pass" or r["final"]!="pass" or r["final_reports"]!=1 for r in cases.values())):
                raise ValueError(f"Unexpected result for {arm}")
            images={}
            for name,(source,) in products.items():
                path=runtime/name
                images[name]=inspect_image(path)
                for suffix in ("actual","expected"):
                    images[name][suffix+"_sha256"]=sha((fixture/(source+"."+suffix)).read_bytes())
                path.rename(arm/name)
            runs.append(dict(runner=runner,command=command,images=images))
            fixture.rename(private/f"retired-{i}")
        comparison={}
        for name in products:
            images=[r["images"][name] for r in runs]
            comparison[name]=dict(raw_equal=len({x["raw"] for x in images})==1,
                equal_after_coff_timestamp=len({x["without_coff_timestamp"] for x in images})==1,
                section_differences=[section for section in images[0]["sections"]
                    if len({x["sections"].get(section) for x in images})>1],
                same_native_output=len({x["actual_sha256"] for x in images})==1,
                matches_native_expectation=all(x["actual_sha256"]==x["expected_sha256"] for x in images))
        (args.out/"summary.json").write_text(json.dumps(dict(producers=products,fixed_fixture=str(fixture),
            fixed_runtime=str(runtime),runs=runs,comparison=comparison),indent=2))
        print(f"{len(products)} freshly rebuilt executables in each of three runs")


if __name__=="__main__":
    main()
