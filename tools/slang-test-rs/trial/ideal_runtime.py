"""Replay actual RPC costs with file affinity and separate unit and retry phases."""
import argparse
import heapq
import json
from pathlib import Path

from scaling_costs import profile


def replay(groups, slots, history):
    elapsed = 0
    for phase, costs in groups.items():
        order = list(costs)
        if history is not None and phase.endswith("initial"):
            order.sort(key=lambda name: -history.get(phase, {}).get(name, 0))
        free = [0.0] * slots
        for group in order:
            heapq.heapreplace(free, free[0] + costs[group])
        elapsed += max(free)
    return elapsed


def render(root):
    directory = root / "matched-full"
    if not (directory/"1-parity-16.json").is_file():
        return
    groups, stats = {}, {}
    for workers in (4,8,16):
        groups[workers] = {}
        stats[workers] = profile(directory, f"1-B{workers}", groups[workers])
    target = stats[16]
    startup = target["before_first_dispatch_s"]
    cases = []
    for source in (16,8,4):
        r = stats[source]
        for slots in (16,24):
            bound = r["ideal_schedules"][slots]
            cases.append(dict(source_workers=source, slots=slots, startup_s=startup,
                work_s=r["slot_s"], lower_rpc_s=bound["lower_rpc_s"],
                packed_rpc_s=bound["packed_rpc_s"], total_s=startup+bound["packed_rpc_s"]))
    raw = replay(groups[16], 16, None) + startup
    predicted = replay(groups[16], 16, groups[8]) + startup
    train = groups[8]
    names = sorted((name for phase,gs in train.items() if phase.endswith("initial") for name in gs),
                   key=lambda name: -max(train.get(phase,{}).get(name,0) for phase in ("files initial","units initial")))
    assert len(names)==len(set(names))
    (directory/"schedule-from-8.json").write_text(json.dumps(names,indent=2))
    cuda="render-test/cuda"
    extra=target["slot_s"]-stats[8]["slot_s"]
    cuda_extra=target["slot_s_by_route"][cuda]-stats[8]["slot_s_by_route"][cuda]
    saved=target["parent_s"]-predicted
    result=dict(actual=target["parent_s"],replay_observed_order_s=raw,replay_prior_order_s=predicted,
                primary_phase_work=target["phase_work"],scenarios=cases,extra_worker_s=extra,cuda_extra_s=cuda_extra)
    (root/"ideal-runtime.json").write_text(json.dumps(result,indent=2))
    lines=["# How fast could the local full suite run?", "",
           f"The 16-worker Rust run took {target['parent_s']:.1f} s and the matched C++ run took "
           f"{json.loads((directory/'1-A16.json').read_text())['parent_wall_s']:.1f} s. "
           f"The simulator replays the observed Rust order in {raw:.1f} s. Ordering the same whole files by earlier eight-worker costs gives {predicted:.1f} s. "
           f"The modeled headroom is {saved:.1f} s ({100*saved/target['parent_s']:.1f}% of Rust elapsed time).",
           "", "| Worker ceiling | Request costs measured at | RPC work, worker-s | Idealized RPC phase time | With existing startup |",
           "|---:|---:|---:|---:|---:|"]
    for row in sorted(cases,key=lambda c:(c["slots"],-c["source_workers"])):
        lines.append(f"| {row['slots']} | {row['source_workers']} workers | {row['work_s']:.0f} | {row['packed_rpc_s']:.1f} s | {row['total_s']:.1f} s |")
    lines+=["", "For each observed request, the trace estimates dispatch-to-reply elapsed time from event-file offsets sampled roughly every 100 ms. The model sums those durations within each file, keeps each unit as one group, and retains separate initial file, unit and deferred retry phases. A lower bound in each phase is the larger of total worker-seconds divided by slots and the longest group. Scheduling the longest groups first nearly reaches that bound in this trace. The model excludes host-side breaks between requests. It adds the measured 16-worker pre-dispatch interval to every scenario. The smaller runs have a few different recovery attempts.",
            "", f"The 16-worker run spent {startup:.1f} s before first dispatch. Its longest file group was {target['phase_work']['files initial']['longest_group']} "
            f"at {target['phase_work']['files initial']['longest_group_s']:.1f} s of RPC service. Whole-file order can move that work earlier. Individual directives in the group execute in order.",
            "", f"Doubling workers from eight to sixteen added {extra:.0f} worker-seconds of RPC service. The same 1,996 CUDA render requests account for "
            f"{cuda_extra:.0f} of those worker-seconds ({100*cuda_extra/extra:.0f}%). One worker-second represents a request in flight and can include device or driver waits. "
            "These totals cannot isolate compiler work, device creation, transfers, or synchronization.",
            "", "The 16-slot scenario using eight-worker costs assumes the native tools retain their lower service costs under higher concurrency. The 24-slot rows additionally assume 24 independent slots with those same costs. No full-suite 24-worker timing validates those scenarios. The absolute hardware limit remains unmeasured. Case parity also remains open between Rust and C++.",
            "", "[Backend-specific timings](scaling-costs.md) · [CPU occupancy](runtime-activity.md) · [Matched correctness and runtime](matched-limits.md)"]
    trial=root/"schedule-order"
    if (trial/"protocol.json").is_file():
        lines+=["","## Full-suite test of the scheduling change","",
                "The follow-up Rust executable reads an optional order of file groups. Both modes use that executable, the same native tools and 16 workers. The history mode ranks whole files using only the completed eight-worker trace. The trial uses two pairs in opposite orders and reserves fresh fixtures for each command."]
        if (trial/"results.json").is_file():
            rows=json.loads((trial/"results.json").read_text())
            lines+=["","| Pair | Default s | History s | Elapsed change | Default / history peak GiB | Changed final outcomes between orders |",
                    "|---:|---:|---:|---:|---:|---:|"]
            for rep in sorted({r["repetition"] for r in rows}):
                diff=trial/f"{rep}-differences.json"
                runs={r["mode"]:r["metric"] for r in rows if r["repetition"]==rep}
                if not diff.is_file() or set(runs)!={"default","history"}:continue
                a,b=runs["default"],runs["history"]
                delta=b["parent_wall_s"]/a["parent_wall_s"]-1
                lines.append(f"| {rep} | {a['parent_wall_s']:.1f} | {b['parent_wall_s']:.1f} | "
                             f"{100*delta:+.1f}% | {a['peak_job_commit_bytes']/2**30:.1f} / {b['peak_job_commit_bytes']/2**30:.1f} | "
                             f"{len(json.loads(diff.read_text()))} |")
            for rep in sorted({r["repetition"] for r in rows}):
                diff = trial/f"{rep}-differences.json"
                if diff.is_file():
                    changes = json.loads(diff.read_text())
                    if changes:
                        details = ", ".join(f"{case} ({a} → {b})" for case,(a,b) in list(changes.items())[:5])
                        lines += ["",f"Pair {rep} changed {details}. [Per-ID differences](schedule-order/{diff.name})"]
                        if "slang-unit-test-tool/ValidateWithDownstreamCompiler.internal" in changes:
                            lines += ["", "The separately captured native validation worker wrote SPIR-V disassembly into its JSON-RPC response stream. [Direct worker capture](worker-stdout/ValidateWithDownstreamCompiler.wire.json)"]
    startup_rows = []
    for path in sorted(trial.glob("*-events.jsonl")):
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if '"event":"startup"' in line:
                    startup_rows.append((path.name.removesuffix("-events.jsonl"), json.loads(line)["seconds"]))
                    break
    if startup_rows:
        lines += ["", "## Time before the first case", "",
                  "The runner records elapsed time for each sequential startup phase. File discovery is recursive and the runner reads and parses each selected source file serially before dispatch.",
                  "", "| Run | Walk and sort s | Read, parse and select s | Enumerate units s | Prepare manifest s | Load checker and probe backends s | Probe render APIs s | Order groups s | Total startup s |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for key, times in startup_rows:
            fields = ["walk_and_sort_paths", "read_parse_and_select_files", "enumerate_unit_modules",
                      "validate_and_queue_manifest", "load_checker_and_probe_backends", "probe_render_apis", "order_groups"]
            cells = " | ".join(f"{times[name]:.2f}" for name in fields)
            lines.append(f"| {key} | {cells} | {sum(times.values()):.2f} |")
        lines += ["", "The read-and-parse timer covers file I/O, directive parsing, expansion and selection together. A parallel-reader experiment would need to retain sorted file order and prove identical manifests before attributing a speedup to it."]
        result["measured_startup_seconds"] = dict(startup_rows)
        (root/"ideal-runtime.json").write_text(json.dumps(result,indent=2))
    (root/"ideal-runtime.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    render(p.parse_args().root)
