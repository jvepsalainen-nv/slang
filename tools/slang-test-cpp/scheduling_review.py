"""Compare matched scheduling policies using captured release times and native verdicts."""
import argparse
import gzip
import json
from pathlib import Path

from results import compare_console_signals
from phase_model import model as model_phases

def read(path):
    return json.loads(path.read_bytes())


def report(root, out):
    out.mkdir(parents=True, exist_ok=True)
    frozen = read(root / "paired/matrix.json")
    rows = []
    with gzip.open(out / "policy-differences.jsonl.gz", "wt", encoding="utf-8") as diffs:
        for suite in ("default", "generated"):
            stock = root / "paired" / f"{suite}-8-r1-stock"
            reference = read(stock / "protocol.json")
            for mode in ("compatible", "resources", "r1"):
                key = f"{suite}-8-{mode}-prototype"
                directory = root / "paired" / key
                analysis = root / "analysis" / key
                protocol = read(directory / "protocol.json")
                policy = "history" if mode == "r1" else mode
                if (protocol["schedule"] != policy or protocol["executable_sha256"] != frozen["candidate"]
                        or protocol["worker_ceiling"] != 8 or protocol["gpu_ceiling"] != 8
                        or any(protocol[k] != reference[k] for k in ("suite","mask","host","cache","retries"))
                        or protocol["history_sha256"] != (frozen["histories"][suite] if mode == "r1" else None)):
                    raise ValueError(f"{key} does not match the eight-worker policy experiment")
                profile = read(directory / "profile.json")
                trace = read(analysis / "summary.json")
                model = read(analysis / "phase-model.json")
                if "drain_after_last_admission_s" not in model["phases"]["files"]:
                    model = model_phases(directory)
                with (directory/"events.jsonl").open(encoding="utf-8") as events:
                    trace_start_ns = json.loads(next(events))["run"]
                launch_offset = (trace_start_ns-read(directory/"run.json")["launch_utc_ns"])/1e9
                signals = compare_console_signals(stock, directory, diffs)
                windows = trace["five_second_windows"].values()
                rows.append(dict(
                    arm=key, suite=suite, policy=policy,
                    wall_s=profile["elapsed_s"], first_dispatch_s=launch_offset+profile["first_dispatch_s"],
                    first_native_ack_s=trace["first_ack_from_launch_s"],
                    first_disposition_s=launch_offset+profile["first_disposition_s"],
                    half_slots_in_rpc_s=launch_offset+profile["half_slots_in_rpc_s"],
                    phase_discovery_complete_s=trace["discovery_complete_from_launch_s"],
                    eligible_idle_slot_s=profile["eligible_idle_slot_s"],
                    eligible_cpu_waiting_with_full_pool_s=sum(
                        w.get("eligible_cpu_while_pool_full_s", 0) for w in windows),
                    phases=model["phases"], console_signals=signals,
                    file_phase_done_from_launch_s=launch_offset+model["phases"]["files"]["last_done_s"],
                    whole_suite_diff_cases=signals["differences"].get("cases", 0),
                    pre_neural=read(analysis/"pre-neural-summary.json") if suite == "default" else None,
                    pre_neural_initial_groups_done_from_launch_s=(
                        launch_offset + model["pre_neural_initial_groups_done_s"] if suite == "default" else None),
                    pre_neural_last_group_done_from_launch_s=(
                        launch_offset + model["pre_neural_last_group_done_s"] if suite == "default" else None),
                ))
    compatible_times = {r["suite"]: r["wall_s"] for r in rows if r["policy"] == "compatible"}
    for r in rows:
        r["seconds_saved_from_compatible"] = compatible_times[r["suite"]] - r["wall_s"]
    (out / "policies.json").write_text(json.dumps(rows, indent=2))
    lines = ["# Scheduling on eight physical cores", "",
             "Each row uses eight persistent native workers and eight device permits. "
             "Seconds saved is compatible-order wall time minus the listed policy's wall time for the same suite. "
             "Each policy has one measured invocation. "
             "The reference for test outcomes is the first stock run of that suite. "
             "A difference includes a missing ID, a changed sequence of reported attempts and verdicts, "
             "or any final report count other than one. "
             "Eligible idle slot-seconds counts free slots up to the number of individually eligible queued groups "
             "at each instant. Two such groups can still compete for the same path or the last device permit, "
             "so this is an upper bound on idle slot time the scheduler could recover.", "",
             "| Suite | Policy | Wall s | Seconds saved from compatible order | First dispatch s | Four slots in RPC s | First native reply s | First disposition s | File discovery done s | "
             "Eligible idle slot-seconds | Seconds with CPU work queued and all slots assigned | Differing cases |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        lines.append(f"| {r['suite']} | [{r['policy']}]({r['arm']}.zip) | {r['wall_s']:.2f} | {r['seconds_saved_from_compatible']:.2f} | "
                     f"{r['first_dispatch_s']:.2f} | {r['half_slots_in_rpc_s']:.2f} | "
                     f"{r['first_native_ack_s']:.2f} | {r['first_disposition_s']:.2f} | "
                     f"{r['phase_discovery_complete_s'][0]:.2f} | {r['eligible_idle_slot_s']:.3f} | "
                     f"{r['eligible_cpu_waiting_with_full_pool_s']:.2f} | {r['whole_suite_diff_cases']} |")
    lines.extend(["", "## File-phase scheduling headroom", "",
                  "The model holds measured file-group service times fixed. The resource lower bound "
                  "accounts for slots, device permits, the longest group, and serialized output ownership. "
                  "The feasible replay uses longest-ready-first ordering with the recorded release timestamps. "
                  "Those release times depend on the measured run's bounded queue. Making all groups available "
                  "at the start estimates the effect of earlier discovery under the same service costs. "
                  "Changes in native contention can change those costs in a real run.", "",
                  "The measured-release lower bound also includes the earliest possible completion of each "
                  "group given its release time. Its gap to the observed time bounds the saving possible "
                  "through reordering at those release times.", "",
                  "| Suite | Policy | Observed s | Resource lower bound s | Measured-release lower bound s | "
                  "Maximum saving with measured releases s | Feasible with measured releases s | "
                  "Feasible with all groups ready s |", "|---|---|---:|---:|---:|---:|---:|---:|"])
    for r in rows:
        ph = r["phases"]["files"]
        lines.append(f"| {r['arm'].split('-')[0]} | {r['policy']} | {ph['observed_s']:.2f} | "
                     f"{ph['resource_bound_s']:.2f} | {ph['observed_release_bound_s']:.2f} | "
                     f"{ph['observed_s']-ph['observed_release_bound_s']:.6f} | {ph['feasible_same_releases_s']:.2f} | "
                     f"{ph['all_ready_feasible_s']:.2f} |")
    lines.extend(["", "## File-phase drain", "",
                  "The last enqueue is the last initial file group released by discovery. "
                  "The last admission is the point at which every initial file group has an assigned worker. "
                  "Both drain intervals end when the last initial file group finishes. The final column measures "
                  "the rest of the run, including native units, deferred retries and shutdown.", "",
                  "| Suite | Policy | Last enqueue to file completion s | Last admission to file completion s | File completion to parent exit s |",
                  "|---|---|---:|---:|---:|"])
    for r in rows:
        files = r["phases"]["files"]
        lines.append(f"| {r['arm'].split('-')[0]} | {r['policy']} | {files['drain_after_last_enqueue_s']:.3f} | "
                     f"{files['drain_after_last_admission_s']:.3f} | {r['wall_s']-r['file_phase_done_from_launch_s']:.3f} |")
    lines.extend(["", "## Fixed pre-neural workload", "",
                  "The cohort contains default-suite test paths that sort before `tests/neural/`. "
                  "Each policy's manifest is compared with the cases reported by stock. "
                  "The digest covers sorted case IDs, including directive and backend suffixes. "
                  "Elapsed times run from process launch to the last initial group and the last group including retries.", "",
                  "| Policy | Stock IDs | Policy IDs | Identical ID digest | Changed first | Changed final | Initial groups done s | Including retries s |",
                  "|---|---:|---:|---|---:|---:|---:|---:|---:|"])
    for r in rows:
        cohort = r["pre_neural"]
        if cohort is None:
            continue
        same = cohort["stock_case_id_sha256"] == cohort["case_id_sha256"]
        lines.append(f"| {r['policy']} | {cohort['stock_cases']} | {cohort['cases']} | "
                     f"{'yes' if same else 'no'} | {cohort['issues'].get('first', 0)} | "
                     f"{cohort['issues'].get('final', 0)} | {r['pre_neural_initial_groups_done_from_launch_s']:.2f} | "
                     f"{r['pre_neural_last_group_done_from_launch_s']:.2f} |")
    lines += ["", "## Reproducing the comparison", "",
              "Each row's policy links to its queue, phase and fixed-cohort analysis. "
              "The matching run archive contains the coordinator event stream and process-tree samples. "
              "[Reproduction commands](../../README.md) · "
              "[Analysis archive hashes](index.json) · [Per-case differences](policy-differences.jsonl.gz) · "
              "[All policy metrics](policies.json)"]
    (out/"README.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    report(args.root.resolve(), args.out.resolve())
