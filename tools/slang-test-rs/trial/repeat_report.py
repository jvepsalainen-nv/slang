"""Publish individual elapsed, memory and first/final verdicts with within-pair changes."""
from collections import Counter
import json
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def first_run_report(root):
    rows=[]
    for label in ("windows-full","linux-cpu"):
        folder=root/("first-run-"+label)
        if not all((folder/f"parity-{arm}.json").is_file() for arm in "BC"):
            continue
        config=read(folder/"inputs.json")
        for arm in config["order"]:
            metric=read(folder/(arm+".json"))
            cache=read(folder/(arm+"-first-run.json"))
            comparison=read(folder/("parity-C.json" if arm=="C" else "parity-B.json"))
            final=comparison["native" if arm=="A" else "rust"]
            peak=metric.get("peak_job_commit_bytes", metric.get("memory_peak_bytes"))
            verified=metric.get("verified_tree_empty_s")
            empty=f"{verified:.2f}" if verified is not None else "unverified"
            rows.append(f"| {label} | {config['order']} | {arm} | {metric['parent_wall_s']:.2f} | {metric['wall_s']:.2f} | {empty} | "
                        f"{peak/2**30:.2f} | {sum(final.values())} | {final.get('failed',0)} | {final.get('gap',0)} | "
                        f"{metric['exit_code']} | {sum(cache['retained_files'].values())} |")
    if not rows:return False
    lines=["# First-launch comparisons", "",
           "Each invocation starts fresh worker processes and receives independent, empty temporary, CUDA, GL and XDG cache directories. The OS page cache and driver caches outside those directories retain host state. The cache records document the effective environment and files retained after each run.", "",
           "Windows runs the unfiltered default suite. WSL selects CPU and LLVM. Both include native units and use eight workers. A is stock C++, B uses persistent Rust workers, and C recycles workers at file boundaries after 128 cases. Peak memory is Windows Job Object commit or Linux cgroup memory.peak.", "",
           "| Platform / suite | Order | Arm | Parent s | Cleanup cutoff s | Verified empty tree s | Peak GiB | Final IDs | Failed | Gaps | Exit | Retained cache and temp files |",
           "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|", *rows,"",
           "[First-launch protocol](first-run-protocol.json)"]
    (root/"first-run.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return True


def render(root):
    lanes = [("windows","full"),("windows","docs"),("linux","cpu"),("linux","docs")]
    rows = []
    for platform, suite in lanes:
        for rep in range(1,6):
            folder=root/f"repeat-{platform}-{suite}-{rep}"
            if not all((folder/f"parity-{arm}.json").is_file() for arm in "BC"):
                continue
            config=read(folder/"inputs.json")
            for arm in "ABC":
                key="C" if arm=="C" else "B"
                first,final=Counter(),Counter()
                with (folder/f"parity-{key}.jsonl").open(encoding="utf-8") as stream:
                    for line in stream:
                        case=json.loads(line)
                        if arm=="A":
                            status=case["native_first"]
                            verdicts=case["native"]
                        else:
                            verdicts=case["rust"]
                            attempts=case["rust_attempts"]
                            status=attempts[0] if attempts else None
                        if status:first[status]+=1
                        if verdicts:final[verdicts[-1]]+=1
                metric=read(folder/(arm+".json"))
                survivors=metric["surviving_descendants"]
                if isinstance(survivors,list):survivors=len(survivors)
                verified_empty=metric.get("verified_tree_empty_s",None if survivors else metric["wall_s"])
                rows.append(dict(platform=platform,suite=suite,round=rep,order=config["order"],arm=arm,
                    parent_s=metric["parent_wall_s"],tree_s=metric["wall_s"],peak_gib=metric.get("peak_job_commit_bytes",metric.get("memory_peak_bytes"))/2**30,
                    first=first,final=final,exit=metric["exit_code"],survivors=survivors,verified_empty_s=verified_empty))
    if not rows:return False
    (root/"paired-full-suites.json").write_text(json.dumps(rows,indent=2))
    lines=["# Repeated local suite comparisons", "",
           "The Windows default and Linux CPU rounds use eight workers. Each generated round uses four. A is stock C++, B is persistent Rust, and C is Rust with worker recycling after 128 cases at file boundaries. All arms in a suite have the same worker ceiling. Every execution gets fresh fixtures and workers with warm OS caches. Both suites include unit registries and overlap in coverage.", "",
           "| Platform / suite | Arm | Complete rounds | Median parent s (range) | Median cleanup cutoff s | Median peak GiB (range) | Paired parent change | Paired cutoff change | Paired peak change |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for platform, suite in lanes:
        native={r["round"]:r for r in rows if r["platform"]==platform and r["suite"]==suite and r["arm"]=="A"}
        for arm in "ABC":
            group=[r for r in rows if r["platform"]==platform and r["suite"]==suite and r["arm"]==arm]
            if not group:continue
            times=[r["parent_s"] for r in group]
            peaks=[r["peak_gib"] for r in group]
            changes=[median(100*(r[k]/native[r["round"]][k]-1) for r in group) for k in ("parent_s","tree_s","peak_gib")]
            lines.append(f"| {platform} / {suite} | {arm} | {len(group)} | {median(times):.2f} ({min(times):.2f}–{max(times):.2f}) | "
                         f"{median(r['tree_s'] for r in group):.2f} | {median(peaks):.2f} ({min(peaks):.2f}–{max(peaks):.2f}) | "
                         f"{changes[0]:+.1f}% | {changes[1]:+.1f}% | {changes[2]:+.1f}% |")
    lines+=["","These totals count measured workstation minutes up to an empty process tree or the 15-second cleanup cutoff. They exclude fixture staging, builds, queueing and report generation. Measuring a production CI critical path requires CI job dependencies and overlapping job timings.","",
           "| Platform / suite | Paired rounds | C++ runner-minutes | Persistent Rust runner-minutes | Bounded Rust runner-minutes |",
           "|---|---:|---:|---:|---:|"]
    for platform, suite in lanes:
        group=[r for r in rows if r["platform"]==platform and r["suite"]==suite]
        if group:
            minutes=[sum(r["tree_s"] for r in group if r["arm"]==arm)/60 for arm in "ABC"]
            lines.append(f"| {platform} / {suite} | {len(group)//3} | {minutes[0]:.2f} | {minutes[1]:.2f} | {minutes[2]:.2f} |")
    lines+=["","| Platform / suite | Round | Order | Arm | Parent s | Cleanup cutoff s | Verified empty tree s | Peak GiB | First failures | Final failures | Gaps | Final IDs | Exit | Children at cutoff |",
            "|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        empty=f"{r['verified_empty_s']:.2f}" if r["verified_empty_s"] is not None else "unverified"
        lines.append(f"| {r['platform']} / {r['suite']} | {r['round']} | {r['order']} | {r['arm']} | {r['parent_s']:.2f} | {r['tree_s']:.2f} | {empty} | "
                     f"{r['peak_gib']:.2f} | {r['first']['failed']} | {r['final']['failed']} | {r['final']['gap']} | "
                     f"{sum(r['final'].values())} | {r['exit']} | {r['survivors']} |")
    lines+=["","First failures count cases whose first reported attempt failed. Gaps are explicitly unsupported Rust cases. Native first attempts use the C++ console's pending-retry records. Windows reports whole-job committed memory. Linux reports cgroup v2 memory.peak including charged file cache. Compare peak memory within each platform. Paired changes use the median of within-round ratios. Mismatched cases prevent an equivalence or rollout claim."]
    (root/"paired-full-suites.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return True
