"""Summarize the three-way local no-outer-retry measurement."""
import json
from pathlib import Path


def report(root):
    d=root/"ellie-full";p=d/"results.json"
    if not p.exists():return False
    rows=json.loads(p.read_text())
    lines=["# Ellie Hermaszewska’s Slang Test Interceptor", "",
           "STI is a Rust wrapper around the production C++ runner. It discovers cases with native dry-run, predicts durations from previous results, runs ordered batches of C++ invocations, staggers GPU-heavy starts and can terminate a batch on its last observed verdict. C++ interprets fixtures and checks compiler results. The trial Rust replacement implements its own discovery, scheduling, result checking and retries and drives the native test-server directly. [Pinned STI source](https://github.com/expipiplus1/slang-test-interceptor/tree/0308da67cd6a904a839c28cd661c1b8f2098c9d8)",
           "", "Ellie reported 88 s for C++ and 40 s for STI with 24 jobs on a Linux Ryzen 7950X3D, 96 GB RAM and RTX 4090, and 22.5 versus 15.5 s at one job on tests/compute. Those are historical measurements from another host and revision. [Upstream benchmark](https://github.com/expipiplus1/slang-test-interceptor/blob/0308da67cd6a904a839c28cd661c1b8f2098c9d8/README.md)", "",
           "## Local full default suite", "",
           "Our Windows experiment uses the SHA-verified published binary, the same native distribution, fresh fixture trees, persistent native test-server mode and identical total concurrency ceilings. All outer retries are disabled in this series. Each STI child is explicitly limited to one native worker. STI retains its own native dry-run discovery and early API filtering. The first STI run starts with an empty timing cache. The warm arms use identical copies of the trained timing snapshot, when the upstream binary produces one. The OS caches are warm throughout.",
           "", "| Coordinator | Workers | Parent s | Tree s | Peak job GiB | Parent CPU s | Average tree CPU cores | Actual reported IDs | Changed shared verdicts | Missing native IDs | Repeated ID reports | Exit | Children at cutoff |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        key,arm,w,m=row["key"],row["arm"],row["workers"],row["metric"]
        n=changed=missing=dups="—"
        if arm=="S":
            n=row["reported_ids"]
            if "parity" in row:
                s=row["parity"]["issues"]
                changed=s.get("changed-verdict",0);missing=s.get("missing-STI-result",0);dups=s.get("repeated-STI-result",0)
        else:
            ledger=d/f"native-rust-{w}.json"
            if ledger.exists():
                s=json.loads(ledger.read_text())
                if arm=="A":n=s["native_final_ids"];changed=missing=dups=0
                else:n=s["rust_final_ids"];changed=s["issues"].get("final-verdict",0);missing=s["issues"].get("missing-rust-manifest",0);dups=s["issues"].get("duplicate-rust",0)
        label={"A":"Stock C++","B":"Independent Rust","S":"STI "+key.partition("-")[2]}[arm]
        if key=="S16-cold" and (d/"intervention.json").exists():label="STI original, stopped in requeue loop"
        if key=="S8-cold" and (d/"S8-cold.stop-request.json").exists():continue
        if key not in ("S16-cold","S8-cold") and m.get("supervisor_intervention"):
            label+=" (time to intervention)"
        cores=(m["tree_user_cpu_s"]+m["tree_kernel_cpu_s"])/m["parent_wall_s"]
        lines.append(f"| {label} | {w} | {m['parent_wall_s']:.2f} | {m['wall_s']:.2f} | {m['peak_job_commit_bytes']/2**30:.2f} | {m['parent_cpu_s']:.1f} | {cores:.1f} | {n} | {changed} | {missing} | {dups} | {m['exit_code']} | {m['surviving_descendants']} |")
    controls={(r["workers"],r["arm"]):r["metric"] for r in rows if r["arm"] in ("A","B")}
    comparable=[r for r in rows if r["arm"]=="S" and r.get("warning_filtered") and
                not r["metric"].get("supervisor_intervention") and "parity" in r and
                all((r["workers"],arm) in controls for arm in ("A","B"))]
    if comparable:
        lines+=["","## Elapsed time against the same worker limit","",
                "Each measurement is one invocation of the complete Windows default suite. Elapsed time ends when the coordinator returns. The STI cache column refers to its prior test timing history. All runs used warm host caches.",
                "", "| Workers | STI timing history | C++ s | Our Rust s | STI s | STI / C++ | STI / our Rust | STI verdict events | Distinct STI IDs |",
                "|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
        for r in sorted(comparable,key=lambda r:(r["workers"],r["key"])):
            w=r["workers"];a=controls[w,"A"]["parent_wall_s"];b=controls[w,"B"]["parent_wall_s"]
            t=r["metric"]["parent_wall_s"];p=r["parity"]
            history="warm" if r.get("cache_before") else "empty"
            if r.get("batch_override"):history+=f", {r['batch_override']} selectors per batch"
            lines.append(f"| {w} | {history} | {a:.1f} | {b:.1f} | {t:.1f} | {t/a:.2f}× | {t/b:.2f}× | {p['sti_reported_occurrences']:,} | {r['reported_ids']:,} |")
        warm={r["workers"]:r for r in comparable if r.get("cache_before") and r.get("batch_override")}
        if 8 in warm and 16 in warm:
            low,high=warm[8],warm[16]
            if low["cache_before"]==high["cache_before"] and low["batch_override"]==high["batch_override"]:
                slow,fast=low["metric"]["parent_wall_s"],high["metric"]["parent_wall_s"]
                peak8=low["metric"]["peak_job_commit_bytes"]/2**30
                peak16=high["metric"]["peak_job_commit_bytes"]/2**30
                lines+=["",f"With identical timing history and {low['batch_override']} selectors per batch, "
                        f"moving from 8 to 16 STI workers changed elapsed time by {(fast/slow-1)*100:+.1f}% "
                        f"({slow/fast:.2f}× speedup) and peak job commit from {peak8:.2f} to {peak16:.2f} GiB. "
                        f"The runs produced {low['parity']['sti_reported_occurrences']:,} and "
                        f"{high['parity']['sti_reported_occurrences']:,} verdict events, respectively."]
        lines+=["","The process-tree memory peaks and verdict discrepancies appear above. [CPU cores and workers actually running](runtime-activity.md)"]
    lines+=["","The per-case STI reconciliation preserves each test event from the published binary, including duplicates. An unmatched native verdict does not automatically mean the test was skipped: a wrapper can filter it, fail to parse it, or lose it after a worker crash. The raw event CSV, process logs, per-ID differences, cache hashes and native/Rust attempt records are archived. Use the same-case ledger before interpreting elapsed differences. A missing terminal report is itself a rollout issue.",
            "","STI’s longest-first timing history and its GPU launch staggering can be evaluated independently in the replacement runner. Reusing the C++ interpreter has a different migration boundary from replacing it. The original C++ binary remains necessary for every STI batch. [Scheduler implementation](https://github.com/expipiplus1/slang-test-interceptor/blob/0308da67cd6a904a839c28cd661c1b8f2098c9d8/src/scheduler.rs)"]
    if (d/"intervention.json").exists():
        lines+=["","The unfiltered 16-worker STI invocation repeatedly scheduled the native Metal-compiler warning after genuine jobs drained. A supervisor stopped that run. Its seconds are time to intervention. The unfiltered eight-worker repeat was withdrawn. The filtered runs use the released binary and an exact-match ignore expression for that one line. The expression matches zero native IDs."]
    for row in rows:
        stop=row["metric"].get("supervisor_intervention")
        if stop and row["key"]!="S8-cold":
            lines.append(f"- {row['key']} stopped after {stop['reason']}.")
        if row.get("batch_override"):
            lines.append(f"- {row['key']} used a maximum of {row['batch_override']} selectors per native command to fit the Windows command-line limit. It started with the same trained timing snapshot as the other warm arms.")
    from ellie_trial import batch_accounting
    audits={}
    for r in rows:
        if r["arm"]=="S":audits[r["key"]]=batch_accounting(d/f"{r['key']}-events.csv")
    if audits:
        (d/"batch-accounting.json").write_text(json.dumps(audits,indent=2))
        lines+=["","## Do native verdicts belong to the requested batch?","",
                "| Run | Batch starts | Requested batch entries | Native result events outside their batch IDs |",
                "|---|---:|---:|---:|"]
        for k,v in audits.items():
            c=v["counts"];lines.append(f"| {k} | {c.get('batch_starts',0)} | {c.get('listed_requests',0)} | {c.get('events_outside_batch_list',0)} |")
        lines+=["","The audit normalizes the native first-directive .0 suffix and retains each backend. STI removes the API when constructing native command-line selectors and when computing its timing keys. On the pinned Slang revision multiple selected backend cases can share the same numbered source directive. A native child can therefore report sibling routes. Its reports can credit work outside the assigned batch and repeat in other batches."]
        first=next((x for v in audits.values() for x in v["examples"]),None)
        if first:lines.append(f"One observed case was `{first['observed']}`. The batch listed {', '.join(chr(96)+s+chr(96) for s in first['requested'])} for that same file.")
    (root/"ellie-comparison.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return True


if __name__=="__main__":
    import sys
    report(Path(sys.argv[1]))
