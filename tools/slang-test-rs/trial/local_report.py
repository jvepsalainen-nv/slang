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
        "**Decision: retain C++ as the test gate.** The Rust runner executes real compiler, reflection, unit and GPU compute tests. The unfiltered corpus has runner compatibility gaps and mismatched verdicts. A faster red invocation cannot qualify for rollout.",
        "",f"The source revision is \x60{host['source']}\x60. The frozen candidate is \x60{host['candidate']}\x60. Both arms use the same pinned native distribution within each OS. The host has an {host['processor']['Name']} and an NVIDIA GeForce RTX 4090. WSL and Windows share the physical machine. All measured arms in the frozen local series run sequentially.",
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
    slice_path=root/"local-slice"/"results.json"
    if slice_path.exists():
        s=read(slice_path); out+=["Five alternate-order repetitions of the initializer-list directory use four workers. N launches native batches. Each batch has a target of sixteen cases and preserves whole files. All four arms use the same CPU and LLVM selection and disable outer retries.",
            "","| Arm | Median seconds | Range seconds | Median peak tree GiB | Matching native outcome sets |","|---|---:|---:|---:|---:|"]
        for arm in "ABCN":
            rs=[r for r in s["rows"] if r["arm"]==arm];v=s["summary"][arm]
            out.append(f"| {arm} | {v['median_wall_s']:.2f} | {min(r['wall_s'] for r in rs):.2f}–{max(r['wall_s'] for r in rs):.2f} | {v['median_peak_job_commit_bytes']/2**30:.3f} | {sum(r['manifest_match'] and r['matches_native_verdicts'] for r in rs)}/5 |")
    else:out.append("The fixed-workload repetition series has no completed summary yet.")
    out+=["","## Recovery and failure detection","",
        "Disposable paired controls cover a passing prefix readback with trailing data, a wrong readback value, a missing baseline, a wrong expected exit, an annotated compiler diagnostic, two directives in one file, a known skip, an expected failure and an empty selection. The fault workload injects loss on request three and repeatable loss or malformed replies on request one. The outer retry policy is disabled for these controls.",
        ""]
    for label,rel in [("Windows paired controls","controls-corrected"),("Linux paired controls","linux-controls-frozen")]:
        p=root/rel/"summary.json"
        if p.exists():
            ss=read(p);out.append(f"- {label}: {sum(not v['discrepancies'] for v in ss.values())}/{len(ss)} invocations matched the declared outcomes.")
    for label,rel in [("Windows transport controls","transport-v4"),("Linux transport controls","linux-transport-frozen")]:
        p=root/rel/"summary.json"
        if p.exists():
            ss=read(p);failed=[k for k,v in ss.items() if not v["passed"]];out.append(f"- {label}: {sum(v['passed'] for v in ss.values())}/{len(ss)} passed. "+(f"Investigate {', '.join(failed)}." if failed else "Startup failure, wrong IDs, truncation, a hung worker and coordinator cancellation all produced the declared outcome."))
    p=root/"linux-oom-frozen"/"summary.json"
    if p.exists():
        s=read(p);out.append(f"- Linux resource limit: the disposable 96 MiB worker cgroup recorded {s['memory_events']['oom_kill']} OOM kills. Coordinator exit {s['exit']}.")
    out+=["","## Reproduction and decision","",
        "The local branch is \x60trial/rust-slang-test\x60. Build the runner with \x60cargo build --release --locked --manifest-path tools/slang-test-rs/Cargo.toml\x60 in the trial worktree. When its submodules are supplied by another checkout, set \x60SLANG_EXTERNAL_DIR\x60 to that checkout's external directory.",
        "","From the trial worktree, use the following command with the four absolute paths for your machine. Choose a new output directory for each run.","",
        "\x60\x60\x60text","python tools/slang-test-rs/trial/local_suite.py SOURCE NATIVE_BIN RUST_EXE OUTPUT --suite default --order CAB","\x60\x60\x60","",
        "Use \x60--suite docs\x60 for the generated corpus. On Linux, run the cgroup supervisor with permission to create a fresh memory-accounted cgroup and pass \x60--user USER\x60 so the tested tools run unprivileged. Each output directory contains inputs.json, the native log, B/C JSONL events, measurement JSON for all arms, and per-case parity JSONL. The initial diagnostic iterations are preserved separately in the parent directory.",
        "","C++ remains authoritative. Local standalone selectors provide rollback by invoking the original slang-test binary with the same fixture and native tool directories. Promotion requires closing executable coverage gaps, resolving changed verdicts, and rerunning full equivalent workloads. The measured times combine scheduling, subprocess lifetime, result handling and the work each runner actually performed."]
    (root/"decision.md").write_text("\n".join(out)+"\n",encoding="utf-8")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);render(p.parse_args().root)
