"""Verify post-trial checker and discovery repairs against the authoritative native runner."""
import hashlib
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from compare import compare
from controls import CASES
from host_lock import local_experiment
from stage import stage


def changed_cases(frozen, repaired):
    """Compare two native/Rust pairs, keeping changes in the native reference visible."""
    def outcomes(folder):
        cases = {}
        with (folder/"parity-B.jsonl").open(encoding="utf-8") as ledger:
            for row in map(json.loads, ledger):
                native = row["native"]
                rust = row["rust"]
                attempts = row["rust_attempts"]
                cases[row["case"]] = {
                    "native": (row["native_first"], native[-1] if native else None),
                    "rust": (attempts[0] if attempts else None, rust[-1] if rust else None),
                }
        return cases

    before, after = outcomes(frozen), outcomes(repaired)
    absent = {"native": (None,None), "rust": (None,None)}
    counts = {"first": Counter(), "final": Counter()}
    changes = []
    for case in sorted(before.keys() | after.keys()):
        old, new = before.get(case,absent), after.get(case,absent)
        if old == new:
            continue
        effects = {}
        for i, stage in enumerate(("first","final")):
            native, rust = old["native"][i], old["rust"][i]
            new_native, new_rust = new["native"][i], new["rust"][i]
            if native != new_native:
                effect = "native reference changed"
            elif rust == new_rust:
                continue
            elif new_rust == native:
                effect = "now agrees"
            elif rust == native:
                effect = "new difference"
            else:
                effect = "different in both"
            effects[stage] = effect
            counts[stage][effect] += 1
        changes.append(dict(case=case, before=old, after=new, effects=effects))
    with (repaired/"changes-vs-frozen.jsonl").open("w",encoding="utf-8") as stream:
        for row in changes:
            stream.write(json.dumps(row)+"\n")
    return counts


def run(root, source, native_bin):
    out = root/"candidate-repairs"
    out.mkdir(exist_ok=True)
    original = "tests/render/update-failure-propagates.slang"
    encodings = ["tests/preprocessor/"+name+".slang" for name in
                 ("utf16_le_bom_crlf", "utf16_be_bom_crlf", "utf8_bom_crlf")]
    controls = "tests/runner-repair-check/"
    selectors = [original, *encodings, controls]
    declared = {"bad-diagnostic": "failed", "nonempty-readback": "failed", "wrong-exit": "failed",
                "good-prefix": "passed", "wrong-buffer": "failed"}
    crate = Path(__file__).resolve().parent.parent
    revision = subprocess.check_output(["git","-C",str(crate),"rev-parse","HEAD"],text=True).strip()
    (out/"protocol.json").write_text(json.dumps(dict(candidate_revision=revision, selectors=selectors,
        expected_controls=declared, expected_encodings=encodings, restore_case=original,
        expected="Native and repaired Rust agree on every selected ID and final outcome. The three BOM cases pass. The original expected-error shader passes on supported routes. Stale readbacks are cleared."),indent=2))
    with local_experiment():
        env=dict(os.environ, SLANG_EXTERNAL_DIR=str(source/"external"))
        with (out/"build.log").open("wb") as stream:
            subprocess.run(["cargo","build","--offline","--locked","--release","--manifest-path",str(crate/"Cargo.toml")],
                           env=env,stdout=stream,stderr=subprocess.STDOUT,check=True)
        candidate = out/"slang-test-rs-repaired.exe"
        shutil.copyfile(crate/"target/release/slang-test-rs.exe",candidate)
        summary = {"candidate_sha256":hashlib.sha256(candidate.read_bytes()).hexdigest()}
        for arm,exe in (("native",native_bin/"slang-test.exe"),("frozen",root/"slang-test-rs-99cc0732a.exe"),("repaired",candidate)):
            fixture = out/("fixtures-"+arm)
            stage(source, fixture)
            folder=fixture/controls
            folder.mkdir()
            shader=(fixture/original).read_text().replace("targets=all","targets=cpu")
            for name in declared:
                body=shader
                baseline=""
                if name=="bad-diagnostic":
                    body=body.replace("//CHECK: could not find shader parameter", "//CHECK: deliberately absent diagnostic")
                elif name=="nonempty-readback":
                    baseline="42\n"
                else:
                    body, baseline=CASES[name+".slang"]
                case=folder/(name+".slang")
                case.write_text(body)
                if baseline is not None:
                    Path(str(case)+".expected.txt").write_text(baseline)
                if name=="nonempty-readback":
                    Path(str(case)+".cpu.actual.txt").write_text("42\n")
            args=[str(exe),"-use-test-server","-server-count","4","-disable-retries",*selectors]
            events=out/(arm+"-events.jsonl")
            if arm!="native":
                args+=["--bin-dir",str(native_bin),"--events",str(events)]
            with (out/(arm+".log")).open("wb") as stream:
                result=subprocess.run(args,cwd=fixture,stdout=stream,stderr=subprocess.STDOUT,timeout=600)
            summary[arm] = {"exit":result.returncode,"command":args}
            if arm!="native":
                parity=compare(out/"native.log",events,out/(arm+"-parity"))
                summary[arm]["issues"]=parity["issues"]
        rows=[json.loads(line) for line in (out/"repaired-parity.jsonl").read_text().splitlines()]
        by_name={r["case"]:r for r in rows}
        assert all(by_name[name]["native"]==by_name[name]["rust"]==["passed"] for name in encodings)
        for name,want in declared.items():
            cases=[r for r in rows if r["case"].startswith(controls+name+".slang")]
            assert cases and all(r["native"]==r["rust"]==[want] for r in cases),name
        originals=[r for r in rows if r["case"].startswith(original)]
        assert originals and any(r["native"]==["passed"] for r in originals)
        assert all(r["native"]==r["rust"] and len(r["native"])==1 for r in rows)
        assert all(summary[arm]["exit"]==1 for arm in ("native","frozen","repaired"))
        summary["verified_final_ids"]=len(rows)
        (out/"verified.json").write_text(json.dumps(summary,indent=2))


if __name__=="__main__":
    run(*(Path(s).resolve() for s in sys.argv[1:]))
