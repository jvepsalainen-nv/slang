"""Report the measured effects of worker lifetime and GPU concurrency independently."""
import json
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def percent(new, old):
    return 100 * (new / old - 1)


def report(root):
    path = root/"parallel-full"/"factorial.json"
    if not path.exists():
        return
    rows = read(path)
    if len(rows) < 4:
        return
    native = read(root/"local-windows-default"/"A.json")
    lines = ["# Why the bounded Rust configuration took longer on Windows", "",
             "All four configurations use the same Rust release executable, eight worker slots, one RTX 4090, the full default corpus and the same native test-server, compiler and plugins. The two additional runs change one setting at a time against the original persistent and bounded configurations. Each cell has one full run and its own freshly staged fixtures.", "",
             "| Worker lifetime | GPU slots | Parent s | Tree s | Peak commit GiB | Worker starts | Planned recycles | RPCs | RPC faults | Cases |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for mode in ("persistent-8","persistent-4","recycle-8","recycle-4"):
        r = rows[mode]
        t, m = r["trace"], r["metrics"]
        lifetime, gpu = mode.split("-")
        lines.append(f"| {lifetime} | {gpu} | {m['parent_wall_s']:.2f} | {m['wall_s']:.2f} | {m['peak_job_commit_bytes']/2**30:.2f} | {t['worker_starts']} | {t['stops'].get('batch boundary',0)} | {t['rpc']} | {t['rpc_faults']} | {t['cases']} |")
    lines.extend(["", f"The native C++ coordinator exited in {native['parent_wall_s']:.2f} s. Its process tree reached the supervisor cutoff at {native['wall_s']:.2f} s. Rust and C++ have differences in case coverage on this suite. The comparisons below hold the Rust executable and fixture set fixed.", "",
                  "| Change | Other setting held fixed | Change in parent time | Change in peak commit |",
                  "|---|---|---:|---:|"])
    for before, after, change, fixed in [
        ("persistent-8","persistent-4","8 → 4 GPU slots","Persistent workers"),
        ("recycle-8","recycle-4","8 → 4 GPU slots","Recycle after 128 cases"),
        ("persistent-8","recycle-8","Enable recycling","8 GPU slots"),
        ("persistent-4","recycle-4","Enable recycling","4 GPU slots")]:
        a,b = rows[before]["metrics"], rows[after]["metrics"]
        elapsed = b["parent_wall_s"]-a["parent_wall_s"]
        lines.append(f"| {change} | {fixed} | {elapsed:+.2f} s ({percent(b['parent_wall_s'],a['parent_wall_s']):+.1f}%) | {percent(b['peak_job_commit_bytes'],a['peak_job_commit_bytes']):+.1f}% |")
    lines += ["","## Where the time went","",
              "The native coordinator already distributes whole files across worker threads. Rust also uses one scheduling thread per worker. In the Rust scheduler, each thread claims a whole file before it waits for the next directive's CPU or GPU permit. If four GPU-class directives are running and the other four threads need that permit next, those threads wait with their files assigned. A queued CPU-ready file then has to wait for a worker. The permit covers the entire case, including compilation and readback. A GPU-class request can be waiting on CPU or driver work.",
              "", "Each planned recycle discards the native process. The Slang global session is created on demand per server and several render backends cache their RHI device inside that process. CUDA explicitly creates a fresh device per call. The lifetime comparison measures the combined costs and benefits, including process startup and cache loss. It does not time individual device creations.",
              "", "| Configuration | Peak outstanding RPCs | Dispatches with 8 RPCs outstanding | Mean outstanding RPCs, whole invocation | Mean outstanding GPU-class RPCs | Coordinator CPU / process-tree CPU |",
              "|---|---:|---:|---:|---:|---:|"]
    for mode in ("persistent-8","persistent-4","recycle-8","recycle-4"):
        t,m = rows[mode]["trace"],rows[mode]["metrics"]
        avg = ["—","—"]
        if t["rpc_slot_seconds"]:
            avg = [f"{v/m['parent_wall_s']:.2f}" for v in t["rpc_slot_seconds"]]
        share = "—"
        if "parent_cpu_s" in m:
            total = m["tree_user_cpu_s"] + m["tree_kernel_cpu_s"]
            share = f"{m['parent_cpu_s']:.1f} / {total:.1f} s ({100*m['parent_cpu_s']/total:.1f}%)"
        full = t["outstanding_at_dispatch"].get("8",0)
        lines.append(f"| {mode} | {t['peak_outstanding_rpc']} | {100*full/t['rpc']:.1f}% | {avg[0]} | {avg[1]} | {share} |")
    digests = len({v["trace"]["final_digest"] for v in rows.values()})
    lines.extend(["", f"The four full Rust runs produced {digests} distinct maps of case IDs to final verdicts. Raw event ledgers preserve every difference. The first pair recorded event order. The two later configurations also sampled the flushed ledger byte offset every 100 ms to estimate time-weighted occupancy. The dispatch percentage counts events. GPU hardware utilization was not measured. Job CPU time includes the coordinator and native descendants.", ""])
    scale = root/"parallel-scale"/"scaling.json"
    if scale.exists():
        small = read(scale)
        lines += ["## Worker-count scaling on the same fixtures", "",
                  "The fixed mixed CPU/GPU selection is `tests/autodiff-dstdlib/`. Both coordinators use persistent workers, identical native tools, default target expansion and disabled outer retries. Each cell uses the median of alternate-order local runs. Speedup is relative to that coordinator at one worker.", "",
                  "| Coordinator | Workers | Runs | Median parent s | Speedup | Peak commit GiB, median | Runs matching C++ final IDs and verdicts |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for arm in "AB":
            one = median(r["metrics"]["parent_wall_s"] for r in small if r["config"]==arm+"1")
            for n in ("1","4","8","16"):
                rr = [r for r in small if r["config"]==arm+n]
                duration = median(r["metrics"]["parent_wall_s"] for r in rr)
                matches = sum(not any(k!="first-verdict" and v for k,v in r.get("parity",{}).items()) for r in rr)
                peak = median(r["metrics"]["peak_job_commit_bytes"] for r in rr)/2**30
                lines.append(f"| {'C++' if arm=='A' else 'Rust'} | {n} | {len(rr)} | {duration:.2f} | {one/duration:.2f}× | {peak:.2f} | {matches}/{len(rr)} |")
        lines.append("")
        sample = root/"parallel-scale"/"1-B16-events.jsonl"
        with sample.open(encoding="utf-8") as events:
            files = {e["file"] for e in map(json.loads,events) if e["event"]=="manifest"}
        lines.append(f"The {len(files)} whole source files limit the number of independently schedulable groups in this mixed sample. The separate compiler-only selection has more independent files.")
        lines.append("")
    lines += ["Reproduce with `tools/slang-test-rs/trial/parallel_study.py full SOURCE NATIVE_BIN RUST_EXE OUTPUT --baseline ORIGINAL_FULL_RESULTS` and `parallel_study.py scale SOURCE NATIVE_BIN RUST_EXE OUTPUT`. Use the Rust binary hash recorded in the protocol. The full factorial study measures scheduling policy on the original survey candidate. The separate repeated generated suite uses the follow-up candidate with the native retry ceiling."]
    (root/"parallelism.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__=="__main__":
    import sys
    report(Path(sys.argv[1]))
