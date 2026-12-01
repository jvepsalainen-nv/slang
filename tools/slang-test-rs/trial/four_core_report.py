"""Publish the comparable four-worker full-suite results, retaining the CPU affinity distinction."""
import json
from pathlib import Path
import sys

from activity_report import summarize


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def render(root):
    out = root / "four-workers"
    if not (out / "protocol.json").is_file():
        return
    protocol = read(out / "protocol.json")
    logical_ids = ", ".join(map(str, protocol["selected_logical_cpus"]))
    lines = ["# C++ and Rust at four workers", "",
             f"Both runners used four persistent workers, disabled outer retries and ran the default Windows suite including both unit modules. The pinned pair used logical CPUs {logical_ids}, one thread on each of four distinct cores in the highest Windows efficiency class. A Windows Job Object applied the same affinity to the coordinator and every descendant. The unrestricted pair could use all 24 cores, as in the eight- and sixteen-worker profiles. One observation per configuration.",
             "", "| CPU affinity | Runner | Command s | Through cleanup s | Peak job GiB | Mean cores | Mean / peak native groups on CPU | Final cases | Failed / gaps | Exit | Children at cutoff |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    notes = []
    for mode, label in (("pinned", "Four cores"), ("unrestricted", "All cores")):
        directory = out / mode
        if not (directory / "parity.json").is_file():
            continue
        parity = read(directory / "parity.json")
        elapsed = []
        for arm, name, key in (("A", "C++", "native"), ("B", "Rust", "rust")):
            metric = read(directory / (arm+"4.json"))
            if mode == "pinned":
                assert metric["job_affinity_mask"] == metric["coordinator_affinity_mask"] == protocol["pinned_job_mask"]
            else:
                assert "job_affinity_mask" not in metric
            profile = summarize(read(directory / (arm+"4.activity.json")), metric)
            workers = profile["distribution"]["worker_running"]
            elapsed.append(metric["parent_wall_s"])
            status = parity[key]
            lines.append(f"| {label} | {name} | {elapsed[-1]:.2f} | {metric['wall_s']:.2f} | "
                         f"{metric['peak_job_commit_bytes']/2**30:.2f} | {profile['mean_cores']:.2f} | "
                         f"{workers['mean']:.2f} / {workers['peak']} | {sum(status.values()):,} | "
                         f"{status.get('failed',0)} / {status.get('gap',0)} | {metric['exit_code']} | {metric['surviving_descendants']} |")
        a, b = elapsed
        issues = parity["issues"]
        notes.append(f"{label}. C++ minus Rust was {a-b:.2f} s ({100*(a-b)/a:.1f}% of C++ elapsed). "
                     f"The shared IDs had {issues.get('final-verdict',0)} changed final verdicts. "
                     f"{issues.get('missing-rust-manifest',0)} native IDs were absent from the Rust manifest and "
                     f"{issues.get('missing-native-final',0)} IDs had no native final record. "
                     f"[Per-case comparison]({mode}/parity.jsonl)")
    for note in notes:
        lines += ["", note]
    lines += ["", "Command time ends when the coordinator returns. Cleanup time includes waiting for descendants, with a 15-second cutoff. CPU means use accumulated process-tree CPU seconds divided by command time. Peak memory is whole-job committed memory. The timing differences include differences in executed cases and verdicts."]
    (out / "comparison.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    render(Path(sys.argv[1]))
