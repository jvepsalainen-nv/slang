"""Report only head-to-head runs with equal concurrency policies."""
from collections import Counter
import json
from pathlib import Path
from statistics import median


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def matched_report(root):
    lines=["# C++ and Rust at matching worker limits", "",
           "The stock comparison uses the same worker count, the same native tools and no separate GPU cap for both coordinators. Both use persistent workers. A separate mixed-limit comparison applies an eight-worker total and a four-case GPU limit to both. The compiler-only selection disables outer retries for both. The full-suite runs retain the production retry settings. The Rust executable for these experiments is the retry-corrected follow-up, revision `99cc0732a`.", ""]
    has_results=False
    for name,title in (("full","Entire Windows default suite"),("docs","Complete generated suite and unit modules"),
                       ("class","Eight total workers and four GPU-class permits"),("compiler-tree","Compiler-only throughput across the default tree")):
        d=root/("matched-"+name)
        if not (d/"results.json").exists():continue
        rows=load(d/"results.json")
        proto=load(d/"protocol.json")
        if not rows:continue
        has_results=True
        lines+=["## "+title,""]
        if name in ("full","docs"):
            lines+=["Both arms use unrestricted default target selection for this suite and the standard native unit modules. Every discovered case stays in the ledger, including skips and failures. Both suites include unit modules, so their case counts overlap.", ""]
        if name=="docs":
            lines+=["The four-worker paired generated-suite repetitions are reported in [the trial decision](decision.md). These eight- and sixteen-worker runs use the same release and expected-failure list.", ""]
        if name=="compiler-tree":
            files=(d/"include-files.txt").read_text().splitlines()
            dirs=Counter(f.split("/")[1] for f in files)
            lines+=[f"The preselected {len(files)} whole source files across {len(dirs)} test directories contain {proto['expected_cases']} case IDs. The largest contributions by file count are "+", ".join(f"{key} ({n})" for key,n in dirs.most_common(5))+". Selection uses command and API requirements without consulting verdicts. This secondary experiment estimates compiler throughput. The unfiltered suites above determine the production trial decision. Medians use parent exit time and runs alternate order.",""]
        if name=="class":
            lines+=["The shipping C++ executable exposes the total worker count. This comparison builds a private copy of its coordinator with a per-case GPU permit. Native compiler, worker binaries and plugins come from the pinned distribution. For IDs present in both runners the coordinator reads the exact Rust GPU-class manifest. Native-only IDs use their declared native API mask. File and unit cases acquire the permit before execution. Native deferred file retries are serial. The original C++ binary remains available to native meta-tests. An uncapped run of the same rebuilt coordinator calibrates the build against the stock eight-worker control.",""]
        lines+=["| Workers | Pairs | C++ parent s | Rust parent s | Rust change, paired | C++ / Rust peak GiB | C++ / Rust tree s | Rust peak outstanding RPCs | Exact final outcome maps |",
                "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        observations=[]
        medians={}
        for count in sorted({r["workers"] for r in rows}):
            aa={r["repetition"]:r for r in rows if r["workers"]==count and r["arm"]=="A" and "parity" in r}
            bb={r["repetition"]:r for r in rows if r["workers"]==count and r["arm"]=="B" and "parity" in r}
            pairs=[(aa[i],bb[i]) for i in sorted(aa.keys() & bb.keys())]
            if not pairs:continue
            def values(k,arm):return [pair[arm]["metric"][k] for pair in pairs]
            ta,tb=[median(values("parent_wall_s",arm)) for arm in (0,1)]
            tree=[median(values("wall_s",arm)) for arm in (0,1)]
            peaks=[median(values("peak_job_commit_bytes",arm))/2**30 for arm in (0,1)]
            pct=median(100*(b/a-1) for a,b in zip(values("parent_wall_s",0),values("parent_wall_s",1)))
            peak=max(b["trace"]["peak_outstanding_rpc"] for _,b in pairs)
            verdicts=sum(not any(v for k,v in b["parity"]["issues"].items() if k!="first-verdict") for _,b in pairs)
            lines.append(f"| {count} | {len(pairs)} | {ta:.2f} | {tb:.2f} | {pct:+.1f}% | {peaks[0]:.2f} / {peaks[1]:.2f} | {tree[0]:.2f} / {tree[1]:.2f} | {peak} | {verdicts}/{len(pairs)} |")
            cores=[median((side["metric"]["tree_user_cpu_s"]+side["metric"]["tree_kernel_cpu_s"])/side["metric"]["parent_wall_s"]
                          for side in (pair[i] for pair in pairs)) for i in (0,1)]
            medians[count]=(ta,tb,peaks,cores)
            for a,b in pairs:
                p=b["parity"];issues=p["issues"]
                observations.append((count,b["repetition"],p["native_final_ids"],p["rust_final_ids"],
                    issues.get("missing-rust-manifest",0),issues.get("missing-native-final",0),
                    issues.get("final-verdict",0),issues.get("first-verdict",0),
                    b["trace"]["rpc_faults"],a["metric"]["exit_code"],b["metric"]["exit_code"]))
        if 16 in medians and 8 in medians:
            eight,sixteen=medians[8],medians[16]
            lines.extend(["", f"Going from eight to sixteen workers changed C++ parent time by {100*(sixteen[0]/eight[0]-1):+.1f}% and Rust parent time by {100*(sixteen[1]/eight[1]-1):+.1f}%. Aggregate CPU time divided by wall time was {eight[3][0]:.1f} and {sixteen[3][0]:.1f} core-equivalents for C++, and {eight[3][1]:.1f} and {sixteen[3][1]:.1f} for Rust. These are averages across the entire process tree."])
        lines+=["","| Workers | Rep | Native IDs | Rust IDs | Missing Rust | Missing native final | Changed final | Changed first | Rust RPC faults | Native exit | Rust exit |",
                "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        lines.extend("| "+" | ".join(map(str,row))+" |" for row in observations)
        if name=="full":
            native=[r["metric"] for r in rows if r["arm"]=="A"]
            rust=[r["metric"] for r in rows if r["arm"]=="B"]
            if (native and all(m["surviving_descendants"]==1 and
                               [p["name"].lower() for p in m.get("survivors",{}).get("sampled",[])]==["mspdbsrv.exe"]
                               for m in native) and rust and all(m["surviving_descendants"]==0 for m in rust)):
                waits=[m["wall_s"]-m["parent_wall_s"] for m in native]
                lines+=["",f"Every measured C++ run had one Microsoft PDB server (mspdbsrv.exe) still alive when the cleanup grace period expired. That added {min(waits):.2f}–{max(waits):.2f} seconds after the C++ command exited. Rust had zero descendants at the cutoff. The parent-time changes in the first table exclude this wait."]
        if name=="compiler-tree":
            br=[r for r in rows if r["arm"]=="B"]
            lines+=["",f"{sum(r['fixture_ids_exact'] for r in br)}/{len(br)} Rust invocations matched the preselected IDs. {sum(r['observed_tools']==[['tool','slangc']] for r in br)}/{len(br)} dispatched only the native slangc tool."]
        if name=="class":
            native=next((r for r in rows if "native_gpu_observed" in r),None)
            if native:
                g=native["native_gpu_observed"]
                lines+=["",f"The C++ counter observed {g['peak']} simultaneous GPU-class cases with a configured cap of {g['limit']}, {g['admissions']} admissions, and {g['unknown']} case entries absent from the shared manifest."]
            cal=d/"native-uncapped-metric.json"
            stock=root/"matched-full"/"1-A8.json"
            if cal.exists() and stock.exists():
                c,s=load(cal),load(stock)
                lines.append(f"The rebuilt uncapped coordinator exited in {c['parent_wall_s']:.2f} s versus {s['parent_wall_s']:.2f} s for stock C++ at eight. This single-pair calibration includes machine and build variation.")
        lines.append("")
    if has_results:
        lines+=["Windows peak memory is aggregate committed memory in the process-tree Job Object. Parent exit approximates the wait for the test command. Tree time includes up to 15 seconds of descendant cleanup. A limit of 16 controls worker slots. An outstanding compiler RPC can include compilation, I/O and an internal wait. Neither a worker count nor an RPC count is a hardware-core utilization measurement.",
                "", "Each output directory contains the command, binary hashes, fixture revision, actual outcomes, attempt ledgers and raw per-invocation timing. The original Rust-only policy comparison is available in [the parallelism report](parallelism.md)."]
        (root/"matched-limits.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return has_results


if __name__=="__main__":
    import sys
    matched_report(Path(sys.argv[1]))
