"""Summarize command and caller coverage against the pinned source and executed ledgers."""
from collections import Counter
import json
from pathlib import Path
import re


def repair_replays(root):
    rows=[]
    for suite, label in (("default","full"),("docs","docs")):
        run=root/("repaired-windows-"+suite)
        frozen=root/f"repeat-windows-{label}-1"
        if not (run/"parity-B.json").is_file():continue
        parity=json.loads((run/"parity-B.json").read_text())
        issues=parity["issues"]
        rows.append(f"| {suite} | {parity['native_final_ids']} | {parity['rust_final_ids']} | {issues.get('missing-rust-manifest',0)} | "
                    f"{issues.get('missing-native-final',0)} | {issues.get('first-verdict',0)} | {issues.get('final-verdict',0)} | "
                    f"[Case ledger]({run.name}/parity-B.jsonl) |")
        if not (frozen/"parity-B.json").is_file():continue
        def cases(folder):
            with (folder/"parity-B.jsonl").open(encoding="utf-8") as stream:
                return {r["case"]:{k:r[k] for k in ("native","rust","native_first","rust_attempts","flags")}
                        for r in map(json.loads,stream)}
        before, after=cases(frozen), cases(run)
        delta=[]
        for case in sorted(before.keys() | after.keys()):
            old,new=before.get(case,{}),after.get(case,{})
            if old!=new:
                delta.append(dict(case=case,frozen=old,repaired=new,
                                  native_final_changed=old.get("native",[])!=new.get("native",[])))
        (run/"changes-from-frozen.jsonl").write_text("".join(json.dumps(r)+"\n" for r in delta),encoding="utf-8")
    if not rows:return []
    return ["","## Full-suite replays after the targeted repairs","",
            "These Windows runs use the separately built candidate from the 16-case checker verification. The default suite uses eight workers and the generated suite uses four. C++ and Rust use normal Release retries and the same native binaries within each pair.","",
            "| Suite | C++ IDs | Rust IDs | Missing from Rust | Missing native final | Changed first | Changed shared final | Evidence |",
            "|---|---:|---:|---:|---:|---:|---:|---|",*rows,"",
            "Where the frozen round at the same worker limit has finished, changes-from-frozen.jsonl in the replay directory lists changes in individual verdicts and attempts, including changes in the native baseline."]


def report(root):
    suite = root / "matched-full"
    source = suite / "fixtures-1-A16/tools/slang-test/slang-test-main.cpp"
    ledgers = [suite / "1-parity-16.jsonl", root / "matched-docs/1-parity-16.jsonl"]
    if not source.exists() or not all(p.is_file() for p in ledgers):
        return False
    table = source.read_text(encoding="utf-8-sig").split("s_testCommandInfos[] = {", 1)[1].split("};", 1)[0]
    handlers = dict(re.findall(r'\{"(\w+)",\s*&(\w+),', table))
    if not handlers:
        raise ValueError("pinned native command table not found")
    counts = {name: Counter() for name in handlers}
    default_only_native, default_only_rust = {}, {}
    compute_mismatches = []
    other_changed = []
    for path in ledgers:
        with path.open(encoding="utf-8") as file:
            for line in file:
                record = json.loads(line)
                name = record["command"] or "(missing Rust manifest)"
                c = counts.setdefault(name, Counter())
                c["native"] += bool(record["native"])
                c["rust"] += bool(record["rust"])
                if record["rust"]:
                    c[record["rust"][-1]] += 1
                c.update(record["flags"])
                if path == ledgers[0]:
                    if name == "COMPARE_COMPUTE" and "final-verdict" in record["flags"]:
                        compute_mismatches.append(record)
                    if "final-verdict" in record["flags"] and record["rust"] != ["gap"] and name != "COMPARE_COMPUTE":
                        other_changed.append(record)
                    if "missing-rust-manifest" in record["flags"]:
                        default_only_native[record["case"]] = record["native"][-1]
                    if "missing-native-final" in record["flags"] and record["rust"]:
                        default_only_rust[record["case"]] = record["rust"][-1]
    lines = ["# Command and caller compatibility", "",
             "The command list comes from the pinned C++ dispatch table. Counts cover one 16-worker Windows default run and one 16-worker generated run with Release retries. They count invocations, including both unit registries in each run. Each row uses the command in the Rust manifest and compares the two final verdicts for the same ID. A skip may prevent the handler from running. A passing count demonstrates only the cases exercised.", "",
             "| Command | C++ callback | Native IDs | Rust IDs | Rust passes | Rust ignored | Explicit gaps | Changed shared verdicts |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for name in sorted(counts):
        c = counts[name]
        callback = handlers.get(name, "unit registry" if name == "UNIT" else "unattributed")
        lines.append(f"| {name} | {callback} | {c['native']} | {c['rust']} | {c['passed']} | "
                     f"{c['ignored']} | {c['gap']} | {c['final-verdict']} |")
    native_outcomes = Counter(default_only_native.values())
    rust_outcomes = Counter(default_only_rust.values())
    aliases = [k for k in default_only_native if k.endswith(" (mtl)") and
               k.removesuffix(" (mtl)")+" (metal)" in default_only_rust]
    alias_matches = sum(default_only_native[k] == default_only_rust[k.removesuffix(" (mtl)")+" (metal)"] for k in aliases)
    legacy_render={"COMPARE_HLSL_RENDER","COMPARE_HLSL_CROSS_COMPILE_RENDER","COMPARE_HLSL_GLSL_RENDER"}
    file_for=lambda key: re.sub(r"(?:\.\d+)?(?: \([^()]+\))?$","",key)
    unqualified={}
    with ledgers[0].open(encoding="utf-8") as stream:
        for row in map(json.loads,stream):
            if row["case"] in default_only_rust and not row["case"].endswith(")"):
                unqualified[file_for(row["case"])]=row["command"]
    alias_ids=set(aliases)|{k.removesuffix(" (mtl)")+" (metal)" for k in aliases}
    groups={}
    records=[]
    for arm,missing in (("C++",default_only_native),("Rust",default_only_rust)):
        for key,status in sorted(missing.items()):
            file=file_for(key)
            path=suite/"fixtures-1-A16"/file
            command=unqualified.get(file)
            if key in alias_ids:
                group="Metal route spelling"
            elif command in legacy_render:
                group="Legacy render target expansion"
            elif command=="PERFORMANCE_PROFILE":
                group="Performance-profile target expansion"
            elif path.is_file() and path.read_bytes()[:2] in (b"\xff\xfe",b"\xfe\xff"):
                group="UTF-16 source discovery"
            elif key.endswith(" (cuda)") and status=="ignored" and path.is_file() and any(
                "DISABLE_TEST" in line and "-cpu" in line for line in path.read_text(errors="replace").splitlines()
            ):
                group="Disabled CPU directive with synthesized CUDA route"
            else:
                group="Unclassified"
            groups.setdefault(group,{}).setdefault(arm,Counter())[status]+=1
            records.append(dict(case=key,reported_by=arm,status=status,group=group,source=file))
    (suite/"discovery-differences.jsonl").write_text("".join(json.dumps(r)+"\n" for r in records),encoding="utf-8")
    def outcomes(counts):
        return ", ".join(f"{n} {status}" for status,n in counts.most_common())
    lines.extend(["", "## Which default-suite IDs differed?", "",
                  f"C++ reported {len(default_only_native)} IDs absent from Rust discovery ({outcomes(native_outcomes)}). "
                  f"Rust reported {len(default_only_rust)} IDs absent from the C++ final ledger ({outcomes(rust_outcomes)}).",
                  "", f"{len(aliases)} native-only IDs ending in (mtl) have a Rust-only counterpart ending in (metal) for the same path and directive. "
                  f"{alias_matches} pairs had the same final disposition on Windows. The native API name table accepts either spelling. "
                  "The main comparison preserves exact identifiers because external skip lists and result consumers can use them.",
                  "", "Native passes omitted by the frozen Rust runner include the big- and little-endian UTF-16 BOM fixtures under tests/preprocessor. "
                  "That revision decodes source bytes as UTF-8 before looking for directives. The targeted repair replay checks both byte orders."])
    lines+=["","| Full default suite, 16 workers | C++-only outcomes | Rust-only outcomes |","|---|---|---|"]
    for group,arms in sorted(groups.items()):
        lines.append(f"| {group} | {outcomes(arms.get('C++',Counter())) or '—'} | {outcomes(arms.get('Rust',Counter())) or '—'} |")
    lines+=["","C++ also synthesizes CUDA records from disabled legacy CPU directives. Those records count as ignored. Frozen Rust excludes disabled templates when synthesizing CUDA cases. For the legacy render and profile fixtures, C++ reports API-qualified IDs. Rust reports an unqualified case when it has no render requirement for the directive. [Every unmatched ID and its group](matched-full/discovery-differences.jsonl)"]
    shader = "tests/render/update-failure-propagates.slang"
    if compute_mismatches and all(r["case"].startswith(shader+" (") and r["native"] == ["passed"] and
                                  r["rust_reason"] == "expected exit 0, observed 1" for r in compute_mismatches):
        example = "matched-full/fixtures-1-B16/"+shader+".vk.actual"
        lines.extend(["", "## Compute verdict differences", "",
                      f"All {len(compute_mismatches)} changed COMPARE_COMPUTE verdicts come from update-failure-propagates.slang on different backends. "
                      "This fixture deliberately binds a missing shader parameter and checks the render tool's exit code 1 and diagnostic with FileCheck. "
                      "Rust rejects exit code 1 before FileCheck examines the transcript. C++ accepts the expected diagnostic and compares the empty readback with the empty reference. "
                      "The Vulkan transcript contains both the requested exit code and the missing-parameter error.",
                      "", f"[Recorded Rust Vulkan transcript]({example})"])
    if other_changed:
        lines += ["","## Other changed verdicts on shared default-suite IDs","",
                  "| Case | C++ → Rust | Rust evidence |","|---|---|---|"]
        for record in other_changed:
            reason=(record.get("rust_reason") or "No ignore reason recorded").splitlines()[0].replace("|","/")
            lines.append(f"| {record['case']} | {record['native'][-1]} → {record['rust'][-1]} | {reason} |")
        outputs=suite/"fixtures-1-B16/tests"
        reflection=outputs/"cross-compile/cpp-resource-reflection.slang"
        actual=Path(str(reflection)+".actual")
        expected=Path(str(reflection)+".64.expected")
        if actual.is_file() and expected.is_file() and actual.read_text()==expected.read_text():
            lines+=["","The CPU reflection transcript matches the checked-in 64-bit reference line for line. C++ selects that reference using pointer width. The frozen Rust runner looked for the unqualified reference."]
        lexical=outputs/"bugs/preproc-lex-failure-2.slang"
        actual, expected=(Path(str(lexical)+suffix) for suffix in (".actual",".expected"))
        if actual.is_file() and expected.is_file():
            a,b=actual.read_text(),expected.read_text()
            normalize=lambda v: re.sub(r"(preproc-lex-failure-2[.]slang)\(\d+\)",r"\1(LINE)",v)
            if a!=b and normalize(a)==normalize(b):
                lines+=["","The preprocessor transcript differs only at diagnostic line numbers. C++ uses IgnoreLineNos for the legacy DIAGNOSTIC_TEST comparator. Frozen Rust compared the full transcript."]
        bad=outputs/"diagnostics/char-literal-errors-utf8.slang"
        if bad.is_file():
            try:bad.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                lines+=["","The character-literal diagnostic fixture contains intentionally malformed UTF-8. Frozen Rust failed while decoding the test source to check its annotations. The separate malformed-input bug case failed in the JSON reply decoder."]
        hash_case="tests/ir/string-literal-hash-reflection.slang"
        transcript=suite/"fixtures-1-B16"/(hash_case+".actual")
        if transcript.is_file() and any(r["case"]==hash_case and r["native"]==["passed"] for r in other_changed):
            output=transcript.read_text(encoding="utf-8").partition("standard output = {\n")[2].removesuffix("}\n")
            try:json.loads(output)
            except json.JSONDecodeError as err:
                token=r"\0x083"
                if token in output[max(0,err.pos-1):err.pos+8] and token in (suite/"fixtures-1-A16"/hash_case).read_text():
                    lines+=["",r"The reflection tool returned success and emitted the nonstandard escape `\0x083` inside a hashed string. The fixture explicitly checks for those bytes. Stock C++ accepted the transcript with Slang's JSON parser and FileCheck. Frozen Rust's strict JSON parser rejected it before FileCheck."]
        skip_case="tests/language-feature/switch-fallthrough/fallthrough-target-legalization.slang.1"
        if any(r["case"]==skip_case and r["rust"]==["ignored"] for r in other_changed):
            manifest=None
            dispatched=False
            mask=None
            with (suite/"1-B16-events.jsonl").open(encoding="utf-8") as stream:
                for event in map(json.loads,stream):
                    if event["event"]=="backend_probe":mask=event["mask"]
                    if event.get("case")!=skip_case:continue
                    if event["event"]=="manifest":manifest=event
                    if event["event"]=="dispatch":dispatched=True
            if manifest and not dispatched and mask is not None and mask&1==0:
                args=manifest["args"]
                if any(a=="-pass-through" and b=="none" for a,b in zip(args,args[1:])):
                    lines+=["","The Rust manifest for the HLSL 5 switch-fallthrough case specifies `-pass-through none`. Its backend probe starts at index one, leaving the bit for `none` clear. The Rust requirement check interprets that clear bit as an unavailable tool and returns ignored before dispatch. The C++ case passed."]
    lines.extend(repair_replays(root))
    ci = json.loads((root / "ci-matrix.json").read_text())
    flags = Counter()
    for lane in ci["lanes"].values():
        for command in lane["commands"]:
            args = command["argv"]
            if args is None:
                raise ValueError(f"unparsed CI command: {command['raw']}")
            flags.update(set(a for a in args[1:] if a.startswith("-")))
    lines.extend(["", "## Production callers", "",
                  "These flags occur in the archived native CI invocations. The count is the number of invocations containing each spelling. Historical commands, adapter probes, job IDs and case membership are in [the pinned matrix](ci-matrix.json). Local Release measurements establish behavior only on the workstation.",
                  "", "| Flag | Recorded invocations |", "|---|---:|"])
    lines.extend(f"| {flag} | {n} |" for flag, n in sorted(flags.items()))
    lines.extend(["", "## Replacement boundary", "",
                  "| Behavior | Evidence and limits |", "|---|---|",
                  "| Discovery, selection and target expansion | The implementation reads categories, include/exclude lists, prefixes, expected failures and synthesized targets. The full-suite ledger retains path, directive number and backend in each case ID. Missing and extra IDs remain visible in the matched comparison. |",
                  "| Execution order | Each file is scheduled as an ordered group. The unit phase follows file completion. Stateful language-server directives return an explicit gap. Rust has no shared slangd session for them. |",
                  "| Result checking | The checker resolves numbered references. Paired controls exercise expected exits, multi-directive sources, diagnostics and prefix-buffer behavior. The output audit compares retained files independently of final verdicts. |",
                  "| Reporting and transport | The Rust runner emits console verdicts and JSONL manifest, RPC, attempt, final and lifecycle events. Tool failures, transport replays and outer retries remain distinguishable. Compatibility with every native reporting format remains unverified. |",
                  "| Native adapters | Rust calls the compiler backend probe, unit registry and FileCheck through the native bridge. Native test-server workers invoke the compiler and test tools. Native units may themselves launch other processes. |",
                  "| Local rollout | C++ stays authoritative. The M:N scheduler comparison uses identical native tools. Multi-revision production shadow rates and hardware-specific CI coverage are outside this local trial. |",
                  "", "[Matched results and case differences](matched-limits.md) · [Trial decision and fault controls](decision.md)"])
    (root / "compatibility.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


if __name__ == "__main__":
    import sys
    report(Path(sys.argv[1]))
