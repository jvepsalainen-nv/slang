"""Summarize locally recorded job/cgroup metrics together with the actual parity gate."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))
def render(root):
    host=read(root/"host.json")
    out=["# Slang Rust runner trial on the local workstation","",
        "**Decision — retain C++ as the test gate.** The Rust runner executes real compiler, reflection, unit and GPU compute tests. The unfiltered corpus has runner compatibility gaps and mismatched verdicts. A faster red invocation cannot qualify for rollout.",
        "",f"The source revision is \x60{host['source']}\x60. The initial survey candidate is \x60{host['candidate']}\x60. The primary matched and repeated Windows runs use the retry-corrected candidate \x6099cc0732a\x60. Both arms use the same pinned native distribution within each OS. The host has an {host['processor']['Name']} and an NVIDIA GeForce RTX 4090. WSL and Windows share the physical machine. All measured arms in the frozen local series run sequentially.",
        "","## Full local suite runs","",
        "A is the C++ runner. B is Rust with persistent native workers. C is the same Rust executable with recycling after 128 cases at file boundaries and a separate GPU concurrency limit. The pool has eight workers for the default tree and four for the generated tree. The generated run also discovers both unit modules under the native runner's normal semantics.",
        "","| Platform | Suite | Arm | Seconds | Change vs A | Peak tree GiB | Final records | Failed / gaps / aborted | Ignored | Exit | Children at cutoff |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    parity=[]; gaps=[];examples=[]
    for osname in ("windows","linux"):
        for suite in (("default","cpu","docs") if osname=="linux" else ("default","docs")):
            directory=root/f"local-{osname}-{suite}"
            for arm in "ABC":
                meta=directory/f"{arm}.json"
                if not meta.exists():continue
                r=read(meta);peak=r.get("peak_job_commit_bytes",r.get("memory_peak_bytes"))
                target=directory/"A.json";a=read(target) if target.exists() else None
                duration=r["wall_s"];ratio=f"{100*(duration/a['wall_s']-1):+.1f}%" if a else "pending"
                if arm=="C" and suite!="cpu":ratio="different GPU limit"
                if osname=="linux" and suite=="default":ratio="time to abort"
                rem=r["surviving_descendants"];rem=rem if isinstance(rem,int) else len(rem)
                ledger=directory/("parity-"+arm+".json" if arm!="A" else "parity-B.json")
                states=None
                if ledger.exists():states=read(ledger)["native" if arm=="A" else "rust"]
                else:
                    if arm!="A":
                        states=Counter(json.loads(l)["status"] for l in (directory/(arm+"-events.jsonl")).read_text().splitlines() if '"event":"final"' in l)
                n=sum(states.values()) if states is not None else "pending"
                fl=f"{states.get('failed',0)} / {states.get('gap',0)} / {states.get('aborted',0)}" if states is not None else "pending"
                if arm=="A" and "Stopped scheduling new tests" in (directory/"A.log").read_text(encoding="utf-8",errors="replace"):
                    fl=fl.rsplit(" / ",1)[0]+" / stopped early"
                ig=states.get('ignored',0) if states is not None else "pending"
                out.append(f"| {osname} | {suite} | {arm} | {duration:.2f} | {ratio} | {peak/2**30:.2f} | {n} | {fl} | {ig} | {r['exit_code']} | {rem} |")
                if arm!="A" and ledger.exists():
                    p=read(ledger);i=p["issues"]
                    parity.append(f"| {osname} | {suite} | {arm} | {p['native_final_ids']} | {p['rust_final_ids']} | {i.get('missing-rust-manifest',0)} | {i.get('missing-native-final',0)} | {i.get('final-verdict',0)} | {i.get('first-verdict',0)} | {len(p['transport_faults'])} |")
                    if suite=="default" and arm=="B":
                        details=[json.loads(l)for l in ledger.with_suffix(".jsonl").read_text().splitlines()]
                        families=Counter(x["command"] for x in details if x["rust"]==["gap"])
                        gaps.append(f"- {osname} reported "+", ".join(f"{k} ({v})" for k,v in families.most_common())+".")
                        false_pass=[x["case"] for x in details if x["native"]==["failed"] and x["rust"]==["passed"]]
                        if false_pass:examples.append(f"- {osname} had {len(false_pass)} Rust passes on native failures. One example is \x60{false_pass[0]}\x60.")
    out+=["","The Windows metric is peak committed bytes for all processes in one Job Object. Linux uses a fresh cgroup v2 and includes charged file cache in memory.peak. Compare peaks within one OS. Timing runs from launch through descendant cleanup, with a 15-second grace period. A remaining child is recorded before the measurement supervisor tears down its group. A single full run per arm describes this machine and cache state. It cannot establish a median or p95.",
        "","On WSL, the unfiltered native run hit the built-in cutoff for consecutive failures while running Vulkan neural tests. Early-stop times measure time to abort. Rust enumerates remaining IDs and records an explicit aborted status. The additional default-tree CPU/LLVM selection lets the same machine exercise the rest of the corpus under available CPU backends.",
        "","## Which tests changed outcome?","",
        "| Platform | Suite | Rust arm | C++ IDs | Rust IDs | Missing Rust | Missing native final | Changed final | Changed first | Rust transport faults |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",*parity,"",
        "The comparison ledger retains separate first and final outcomes, expected failures, skips, runner gaps and incomplete cases. A native pending-retry message records a failed first attempt. Native first-attempt inference uses its console output. Rust records each RPC and attempt directly. Ignore, failure and expected failure are separate dispositions.",
        "",*gaps,*examples,"","## Matched CPU/LLVM workload",""]
    series=[p for p in (root/f"repeat-windows-docs-{i}" for i in range(1,6)) if (p/"parity-B.json").exists() and (p/"parity-C.json").exists()]
    if series:
        out[-2:]=["## Repeated Windows generated suite",""]
        out+=["The initial Windows generated run matched all final C++ and persistent Rust results, but Rust retried 187 files which native Release finalized without another attempt. The repeated series uses revision 99cc0732a, which implements the native file-retry ceiling (16 in Release, 100 in Debug). It also narrows legacy CUDA synthesis to render commands. Each row below uses only this follow-up series. The earlier survey remains in the first table.",
              "","| Arm | Runs | Median tree seconds | Min–max tree seconds | Median parent seconds | Median peak GiB | Runs matching all native final IDs and verdicts |",
              "|---|---:|---:|---:|---:|---:|---:|"]
        observations=[]
        import statistics
        for arm in "ABC":
            rows=[read(p/(arm+".json")) for p in series]
            times=[r["wall_s"] for r in rows];parents=[r["parent_wall_s"] for r in rows];peaks=[r["peak_job_commit_bytes"]/2**30 for r in rows]
            matches=len(rows) if arm=="A" else sum(not any(read(p/("parity-"+arm+".json"))["issues"].get(k,0) for k in ("final-verdict","missing-rust-manifest","missing-rust-final","missing-native-final","duplicate-rust","repeated-native-report")) for p in series)
            out.append(f"| {arm} | {len(rows)} | {statistics.median(times):.2f} | {min(times):.2f}–{max(times):.2f} | {statistics.median(parents):.2f} | {statistics.median(peaks):.2f} | {matches}/{len(rows)} |")
        out+=["", "Percent changes below are medians of the within-round Rust/C++ ratios. Negative values mean less elapsed time or memory.","",
              "| Arm | Tree elapsed | Parent elapsed | Peak tree commit |", "|---|---:|---:|---:|"]
        for arm in "BC":
            paired = [(read(p/(arm+".json")), read(p/"A.json")) for p in series]
            changes = [statistics.median(100*(rust[k]/native[k]-1) for rust,native in paired)
                       for k in ("wall_s", "parent_wall_s", "peak_job_commit_bytes")]
            out.append(f"| {arm} | {changes[0]:+.1f}% | {changes[1]:+.1f}% | {changes[2]:+.1f}% |")
        out+=["", "All three repeated arms have four total slots and can run four GPU-class cases. In these repetitions C changes worker lifetime alone. The older survey C used two GPU slots on the generated suite."]
        for p in series:
            entry=dict(path=p.name,order=read(p/"inputs.json")["order"])
            for arm in "ABC":
                mt=read(p/(arm+".json"))
                entry[arm]={k:mt.get(k) for k in ("wall_s","parent_wall_s","peak_job_commit_bytes","surviving_descendants","survivors","exit_code")}
                if arm!="A":entry[arm]["parity"]=read(p/("parity-"+arm+".json"))["issues"]
            observations.append(entry)
        (root/"generated-repetitions.json").write_text(json.dumps(observations,indent=2))
        out+=["","The Windows Job Object records the image name of any process still alive after the 15-second cleanup grace period. In the first round, C++ left mspdbsrv.exe, the Microsoft program-database server. Persistent Rust released its worker jobs. The difference between parent exit and process-tree completion should be retained when estimating developer wait time.",
              "","## Matched CPU/LLVM workload",""]
    for folder in ("local-slice","local-mixed-batches"):
        slice_path=root/folder/"results.json"
        if not slice_path.exists():continue
        if folder=="local-slice":
            description="Five alternate-order repetitions of the initializer-list directory use four workers and the CPU and LLVM selection."
        else:
            out+=["","## Mixed CPU/GPU native batch control",""]
            description="The same 21-file autodiff-dstdlib selection as the parallel scaling experiment uses all available APIs, four total slots and up to four GPU cases."
        s=read(slice_path); out+=[description+" N launches concurrent native C++ batches. C recycles workers at file boundaries. Both have a target of four cases per batch. All four arms disable outer retries.",
            "","| Arm | Median seconds | Range seconds | Median peak tree GiB | Matching native outcome sets |","|---|---:|---:|---:|---:|"]
        for arm in "ABCN":
            rs=[r for r in s["rows"] if r["arm"]==arm];v=s["summary"][arm]
            out.append(f"| {arm} | {v['median_wall_s']:.2f} | {min(r['wall_s'] for r in rs):.2f}–{max(r['wall_s'] for r in rs):.2f} | {v['median_peak_job_commit_bytes']/2**30:.3f} | {sum(r['manifest_match'] and r['matches_native_verdicts'] for r in rs)}/5 |")
    if not (root/"local-slice/results.json").is_file():out.append("The fixed-workload repetition series has no completed summary yet.")
    out+=["","## Recovery and failure detection","",
        "Disposable paired controls cover a passing prefix readback with trailing data, a wrong readback value, a missing baseline, a wrong expected exit, an annotated compiler diagnostic, two directives in one file, a known skip, an expected failure and an empty selection. The fault workload injects loss on request three and repeatable loss or malformed replies on request one. The outer retry policy is disabled for these controls.",
        ""]
    for label,rel in [("Windows paired controls","controls-frozen" if (root/"controls-frozen/summary.json").exists() else "controls-corrected"),("Linux paired controls","linux-controls-frozen")]:
        p=root/rel/"summary.json"
        if p.exists():
            ss=read(p);out.append(f"- {label}: {sum(not v['discrepancies'] for v in ss.values())}/{len(ss)} invocations matched the declared outcomes.")
    for label,rel in [("Windows transport controls","transport-frozen" if (root/"transport-frozen/summary.json").exists() else "transport-v4"),("Linux transport controls","linux-transport-frozen")]:
        p=root/rel/"summary.json"
        if p.exists():
            ss=read(p);failed=[k for k,v in ss.items() if not v["passed"]];out.append(f"- {label}: {sum(v['passed'] for v in ss.values())}/{len(ss)} passed. "+(f"Investigate {', '.join(failed)}." if failed else "Startup failure, wrong IDs, truncation, a hung worker and coordinator cancellation all produced the declared outcome."))
    p=root/"abort-frozen"/"summary.json"
    if p.exists():
        a=read(p)
        out.append(f"- Windows abort control: C++ charged {a['A']['charged']} deferred failures. Rust charged {a['B']['charged']} and explicitly marked {a['B']['explicitly_aborted']} unstarted cases. Both process exit codes were {a['A']['exit']} and {a['B']['exit']}.")
    if (root/"bounded-worker-faults/summary.json").is_file():
        faults=read(root/"bounded-worker-faults/summary.json")
        out.append(f"- Six bounded-batch controls used a four-case batch and one worker. Loss on request three replayed {faults['transient']['transport_replays'][0]} on a fresh worker. The original order reproduced that identity, and changing the order moved the replay to {faults['different-order']['transport_replays'][0]}. After a successful transport replay, the deliberately incorrect output check still failed. [Per-case recovery results](bounded-worker-faults/summary.json)")
    out.append("- In the first Windows generated round, ValidateWithDownstreamCompiler.internal returned raw SPIR-V disassembly at the beginning of a JSON-RPC header. Bounded Rust saw it four times, including request one on two fresh workers.")
    clean=root/"worker-stdout/utf8Decode.wire.json"
    validation=root/"worker-stdout/ValidateWithDownstreamCompiler.wire.json"
    if clean.is_file() and validation.is_file():
        c,v=read(clean),read(validation)
        out.append(f"- Direct RPC to a fresh native test-server produced {v['unframed_bytes']} unframed stdout bytes for the validation unit and {c['unframed_bytes']} for the UTF-8 control. No Rust or C++ coordinator was involved. [Captured validation stream](worker-stdout/ValidateWithDownstreamCompiler.stdout.log)")
        if not c["unframed_bytes"] and v["spirv_header"] and v["invalid_instruction"]:
            out.append("- The rejected unit input contains OpConvertSToF. On this failure path slang-emit.cpp calls the downstream disassembler, and glslang_disassembleSPIRV writes the returned text to stdout. The capture contains that instruction outside the JSON-RPC reply. Redirecting this diagnostic into a diagnostic sink would preserve the protocol framing.")
    if (root/"natural-worker-faults/results.json").is_file():
        out+=["", "Direct native worker replays used the original compiler RPC arguments and a freshly staged fixture. The wire ledger retains the worker exit and raw stdout/stderr for each request. [RPCs and outcomes](natural-worker-faults/results.json)", "",
              "| Request | Worker exit (hex) | Reply for request 1 | Unpaired surrogate |", "|---|---|---|---|"]
        for name,value in read(root/"natural-worker-faults/results.json").items():
            out.append(f"| {name} | {value['exit_hex']} | {'yes' if 1 in value.get('reply_ids',[]) else 'no'} | {value.get('contains_unpaired_surrogate','unknown')} |")
    out.append("- On WSL, forced coordinator termination left both the synthetic worker and its synthetic child alive when run standalone. The control explicitly cleaned them up. The outer cgroup supervisor supplies an additional containment boundary for measured runs.")
    p=root/"linux-oom-frozen"/"summary.json"
    if p.exists():
        s=read(p);out.append(f"- Linux resource limit: the disposable 96 MiB worker cgroup recorded {s['memory_events']['oom_kill']} OOM kills. Coordinator exit {s['exit']}.")
    from reliability import audit
    audit(root)
    rel=read(root/"reliability.json")
    out+=["","### Natural worker events","","| Local suite | Arm | RPC attempts | Lost | Protocol | Timed out | Start failures | Planned batch restarts | Outer retries that passed |","|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for lane,arms in sorted(rel.items()):
        for arm in "BC":
            if arm not in arms:continue
            v=arms[arm];f=v["faults"]
            out.append(f"| {lane.removeprefix('local-')} | {arm} | {v['rpc_attempts']} | {f.get('lost',0)} | {f.get('protocol',0)} | {f.get('timeout',0)} | {f.get('start',0)} | {v['worker_stop_reasons'].get('batch boundary',0)} | {v['outer_retries_passed']} |")
    linux=rel.get("local-linux-default",{}).get("B",{})
    out+=["","The [natural-event ledger](reliability.json) records worker exits observed at the time of a failed RPC and successful replies after a transport replay. Its per-10,000 case-attempt rates cover lost connections, protocol errors, timeouts, worker start failures, recovered outer retries and descendants observed at the cleanup cutoff. RPC rates use requests actually issued. A successful replay confirms a reply and may still produce a failing test verdict."]
    observed=Counter((f.get("worker_exit"),f.get("case","").split("/")[1] if "/" in f.get("case","") else "unit") for f in linux.get("fault_records",[]))
    if observed:
        groups=", ".join(f"{n} {status} exits in {suite}" for (status,suite),n in observed.most_common(3) if status)
        native_signals=rel.get("local-linux-default",{}).get("A",{}).get("native_signal_reports",{})
        out.append(f"\nOn the unfiltered WSL run the persistent Rust coordinator recorded {groups}. Native C++ also reported {native_signals.get('11',0)} signal-11 and {native_signals.get('6',0)} signal-6 worker terminations. The same fixtures could take down fresh workers. The signals locate the failure in the native execution process. They do not establish which compiler or driver component caused it.")
    generated_native=rel.get("repeat-windows-docs-1",{}).get("A")
    if generated_native:
        crashes=generated_native["native_exit_status_reports"].get("-1073741819",0)
        out+=["",f"In the first four-worker Windows generated repetition the C++ log recorded {generated_native['native_loss_reports']} lost requests and {generated_native['native_loss_replays']} fresh-server retry messages. It reported Windows access violation status 0xc0000005 on {crashes} requests. A failure on the replay can produce a second exit report for one logical case. [Native console transcript](repeat-windows-docs-1/A.log)"]
    out+=["","C++ console output reports worker problems and pending retries but does not identify every successful RPC. Per-RPC rate comparisons against C++ would need equivalent native instrumentation. The JSON ledger keeps each Rust fault's case, previous case, PID, request ordinal and recorded exit status.",
        "","## Reproduction and decision","",
        "The local branch is \x60trial/rust-slang-test\x60. Build the runner with \x60cargo build --release --locked --manifest-path tools/slang-test-rs/Cargo.toml\x60 in the trial worktree. When its submodules are supplied by another checkout, set \x60SLANG_EXTERNAL_DIR\x60 to that checkout's external directory.",
        "","From the trial worktree, use the following command with the four absolute paths for your machine. Choose a new output directory for each run.","",
        "\x60\x60\x60text","python tools/slang-test-rs/trial/local_suite.py SOURCE NATIVE_BIN RUST_EXE OUTPUT --suite default --order CAB","\x60\x60\x60","",
        "Use \x60--suite docs\x60 for the generated corpus. On Linux, run the cgroup supervisor with permission to create a fresh memory-accounted cgroup and pass \x60--user USER\x60 so the tested tools run unprivileged. Each output directory contains inputs.json, the native log, B/C JSONL events, measurement JSON for all arms, and per-case parity JSONL. The initial diagnostic iterations are preserved separately in the parent directory.",
        "","C++ remains authoritative. Local standalone selectors provide rollback by invoking the original slang-test binary with the same fixture and native tool directories. Promotion requires closing executable coverage gaps, resolving changed verdicts, and rerunning full equivalent workloads. The measured times include scheduling, worker lifetime, result handling and the work each runner actually performed. Both arms capture console output. Rust also writes a detailed JSONL event stream with dispatch and final-record flushes. Its I/O cost is included. These experiments cannot isolate the effect of the implementation language."]
    ci_path=root/"ci-matrix.json"
    if ci_path.is_file():
        matrix=read(ci_path)
        out.extend(["","## Scope of the rollout decision","",
            f"Archived production logs cover {len(matrix['lanes'])} lanes, {matrix['union_reported_ids']:,} distinct IDs and {matrix['sum_reported_verdicts']:,} reported executions. They establish the baseline invocation history. [Pinned CI commands and adapter probes](ci-matrix.json)",
            "", "The local trial covers Windows and WSL on one RTX 4090 workstation at one Slang revision. Native macOS Metal, dedicated T4 and SM80+ CI jobs, Debug and cross-architecture lanes, first-run disk/driver-cache controls, and a 20-pair multi-revision production shadow series remain unverified. Local runs used warm host caches with fresh worker processes. This trial supports the retain decision. Production-weighted speedup, CI critical-path savings and production flake rates remain unmeasured."])
        out+=["","| Adoption criterion | Local finding |","|---|---|",
              "| All required case IDs, outcomes and outputs agree | Failed on the unfiltered Windows default tree. The per-case and retained-output ledgers identify omitted cases, changed verdicts and artifact differences. |",
              "| Recovery leaves no surviving descendants or masked failures | Failed for standalone Linux coordinator cancellation. The control recorded the surviving worker and child, then sent both SIGTERM. Full Linux suite measurements use a separate cgroup supervisor. |",
              "| At least 10% lower weighted median time, each primary lane within 5% of baseline time and 10% of baseline peak memory growth | A local host omits production lanes in the predeclared geometric mean. The per-suite runtime and memory ratios describe the measured host. The generated Windows suite also showed a slowdown at 16 workers. |",
              "", "[Frozen weighting and thresholds](protocol.txt) · [Paired fault controls](linux-transport-frozen/summary.json)"]
    from compatibility import report as compatibility_report
    if compatibility_report(root):
        out.extend(["", "[Native command coverage and production caller flags](compatibility.md)"])
    if (root/"retained-outputs.md").is_file():
        out.extend(["", "[Full and generated suite output-file differences](retained-outputs.md)"])
    if (root/"selector-check/verified.json").is_file():
        switch = read(root/"selector-check/verified.json")
        out+=["",f"The local selector ran the C++ default, switched to Rust, then returned to the original C++ binary in the same fixture directory. All three invocations exited successfully and reported identical outcomes for {len(switch['case_ids'])} cases. [Commands and selected case IDs](selector-check/verified.json)"]
    from repeat_report import first_run_report, render as repeat_report
    if first_run_report(root):
        out.extend(["","[First launches with isolated temporary and shader cache directories](first-run.md)"])
    if repeat_report(root):
        out.extend(["", "[Paired default and generated repetitions, failures and peak memory](paired-full-suites.md)"])
    from first_failure_report import report as first_failure_report
    if first_failure_report(root):
        out+=["","[Candidate-only first failures and the outcomes of their retries](candidate-first-failures.md)"]
    from four_core_report import render as four_core_report
    four_core_report(root)
    from worker_memory import report as worker_memory_report
    if worker_memory_report(root):
        out+=["","[Native worker memory growth during full-suite runs](worker-memory.md)"]
    if (root/"candidate-repairs/verified.json").is_file():
        fixed=read(root/"candidate-repairs/verified.json")
        out+=["", "## Subsequent candidate repairs", "",
              f"A separately built candidate matched C++ on all {fixed['verified_final_ids']} final IDs in a targeted replay. It reads UTF-16 BOM sources in both byte orders and restores native compute handling for expected tool-error transcripts and empty readbacks. Paired negative controls cover a wrong diagnostic, a nonempty reference with a stale matching buffer, a wrong expected exit and a wrong buffer value. The original timing and parity tables use the frozen binaries. [Targeted checks and binary digest](candidate-repairs/verified.json)"]
    from check_candidate_repairs import changed_cases
    for suite, frozen_suite in (("default","full"),("docs","docs")):
        earlier=root/f"repeat-windows-{frozen_suite}-1"
        later=root/f"repaired-windows-{suite}"
        if not all((folder/"parity-B.json").is_file() for folder in (earlier,later)):
            continue
        old,new=(read(folder/"inputs.json") for folder in (earlier,later))
        for key in ("host","os","suite","revision","workers","timeout_ms","cache"):
            if old[key]!=new[key]:
                raise ValueError(f"{suite} checker replays differ in {key}")
        for path,digest in old["hashes"].items():
            if Path(path).name in ("slang-test.exe","slangc.exe","test-server.exe") and new["hashes"].get(path)!=digest:
                raise ValueError(f"{suite} checker replays used different native tools")
        counts=changed_cases(earlier,later)["final"]
        out+=["",f"On the complete Windows {suite} workload, {counts['now agrees']} case IDs gained final agreement with a stable C++ reference and {counts['new difference']} lost it. The native reference itself changed on {counts['native reference changed']} IDs. [First and final outcomes for every changed case]({later.name}/changes-vs-frozen.jsonl)"]
    from activity_report import render as activity_report
    if activity_report(root):out.extend(["","[CPU occupancy and concurrently executing workers over time](runtime-activity.md)"])
    from ideal_runtime import render as ideal_report
    ideal_report(root)
    if (root/"ideal-runtime.md").is_file():out.extend(["","[Runtime bounds and scheduling experiment](ideal-runtime.md)"])
    from scaling_costs import render as scaling_report
    scaling_report(root)
    if (root/"scaling-costs.md").exists():out.extend(["","[Eight-to-sixteen worker scaling and backend request durations](scaling-costs.md)"])
    from matched_report import matched_report
    if matched_report(root):
        full = root/"matched-full"
        docs = root/"matched-docs"
        def head_to_head(folder):
            a,b = (read(folder/f"1-{arm}16.json")["parent_wall_s"] for arm in "AB")
            return a,b,100*(b/a-1)
        if all((d/f"1-{arm}16.json").is_file() for d in (full,docs) for arm in "AB"):
            a,b,delta=head_to_head(full)
            ag,bg,dg=head_to_head(docs)
            pf=read(full/"1-parity-16.json")
            pg=read(docs/"1-parity-16.json")
            out[3:3]=["",f"At 16 workers with normal retries, the Windows default suite took {a:.1f} s with C++ and {b:.1f} s with Rust ({delta:+.1f}%). Rust missed {pf['issues']['missing-rust-manifest']} native IDs and changed {pf['issues']['final-verdict']} shared verdicts. The complete generated suite took {ag:.1f} s with C++ and {bg:.1f} s with Rust ({dg:+.1f}%). Its {pg['native_final_ids']:,} final outcomes had {pg['issues'].get('final-verdict',0)} shared verdict differences. [Matched worker limits and per-case results](matched-limits.md)"]
        out.extend(["","[Head-to-head measurements at identical worker limits](matched-limits.md) include 16 workers, the full Windows suite and a compiler-only throughput test. Arm C in the survey had its own GPU cap and serves as a policy experiment."])
    from parallel_report import report
    report(root)
    if (root/"parallelism.md").is_file():
        out.extend(["","The full Windows two-factor experiment isolates recycling from the GPU permit limit. A separate mixed-workload experiment measures C++ and Rust at one, four, eight and sixteen workers. [Parallelism measurements](parallelism.md)"])
    out.extend(followup_comparisons(root))
    (root/"decision.md").write_text("\n".join(out)+"\n",encoding="utf-8")


def followup_comparisons(root):
    out=[]
    repaired=[]
    for suite in ("default","docs"):
        folder=root/("repaired-windows-"+suite)
        if (folder/"parity-B.json").is_file():
            native, rust, parity = (read(folder/name) for name in ("A.json","B.json","parity-B.json"))
            issues=parity["issues"]
            repaired.append(f"| {suite} | {native['parent_wall_s']:.2f} | {rust['parent_wall_s']:.2f} | "
                            f"{native['peak_job_commit_bytes']/2**30:.2f} | {rust['peak_job_commit_bytes']/2**30:.2f} | "
                            f"{issues.get('missing-rust-final',0)} | {issues.get('missing-native-final',0)} | "
                            f"{issues.get('final-verdict',0)} | [Case ledger]({folder.name}/parity-B.jsonl) |")
    if repaired:
        out+=["","## Checker repairs on the complete Windows suites","",
              "The native tools and fixtures are pinned. The repaired Rust candidate uses serial file discovery. Missing and extra counts refer to Rust final IDs. Verdict differences count shared IDs.","",
              "| Suite | C++ elapsed (s) | Rust elapsed (s) | C++ peak (GiB) | Rust peak (GiB) | Missing | Extra | Final verdict differences | Evidence |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---|",*repaired]
    startup=[]
    for suite in ("default","docs"):
        for workers in (4,8,16):
            folder=root/"startup-scheduling"/f"{suite}-{workers}"
            if not (folder/"results.json").is_file():
                continue
            arms=read(folder/"results.json")
            serial, parallel=arms["serial"],arms["readers"]
            times=" | ".join(f"{arms[k]['seconds']:.2f}" for k in ("cpp","serial","readers","mixed"))
            startup.append(f"| {suite} | {workers} | {times} | {serial['dispatch_s']:.2f} | "
                           f"{parallel['dispatch_s']:.2f} | [Measurements](startup-scheduling/{folder.name}/results.json) |")
    if startup:
        out+=["","## Windows startup and scheduling follow-up","",
              "Each row uses equal worker limits, normal retries and a fresh fixture for each arm. The parallel-reader arm keeps the serial file order. The reordered arm also uses duration history. Elapsed times end at coordinator exit. Dispatch times use sampled Rust event-file offsets. Each linked measurement includes per-arm peak job memory and per-case parity counts.","",
              "| Suite | Workers | C++ elapsed (s) | Serial Rust (s) | Parallel readers (s) | Parallel readers and reordering (s) | Serial first dispatch (s) | Parallel first dispatch (s) | Evidence |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---|",*startup]
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);render(p.parse_args().root)
