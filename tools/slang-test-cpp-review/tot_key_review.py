"""Audit the full-suite ordering trial and package its measurements."""

import argparse
from collections import Counter
import csv
import gzip
from hashlib import file_digest
from importlib.util import find_spec
import json
from pathlib import Path
from statistics import mean
import subprocess
import sys
from zipfile import ZipFile

from archive_evidence import bundle, digest
from ci_config_review import cases, compare_programs
from replay_trial_review import read, save
from stock_port_review import replay_inventory
from strong_scaling import native_method_sequences
from tot_device_order import audit
from tot_key_trial import ORDER


def chart_python():
    if all(find_spec(module) is not None for module in ("reportlab", "PIL", "pypdfium2")):
        return Path(sys.executable)
    bundled = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
    if bundled.is_file():
        return bundled
    raise RuntimeError("Run the review with a Python environment containing ReportLab, Pillow and pypdfium2.")


def shader_outputs(arm, groups):
    fixture = Path(read(arm / "protocol.json")["fixture"])
    outputs = {}
    for directory in {Path(group).parent for group in groups}:
        for path in (fixture / directory).glob("*.actual*"):
            relative = path.relative_to(fixture).as_posix()
            stem, ext, suffix = relative.lower().rpartition(".slang.")
            if ext and stem + ".slang" in groups and "actual" in suffix.split("."):
                outputs[relative] = digest(path)
    return outputs


def differences(before, after):
    return [(key, before.get(key), after.get(key)) for key in sorted(before.keys() | after.keys())
            if before.get(key) != after.get(key)]


def compare(left, right, dest, outputs):
    before, after = [cases(arm / "cases.jsonl") for arm in (left, right)]
    changed = differences(before, after)
    methods = None
    if all((arm / "events.jsonl").exists() for arm in (left, right)):
        methods = differences(native_method_sequences(left), native_method_sequences(right))
    with gzip.open(dest, "wt", encoding="utf-8") as stream:
        for kind, rows in (("visible-case", changed), ("native-method", methods or [])):
            for case, lhs, rhs in rows:
                stream.write(json.dumps(dict(kind=kind, case=case, left=lhs, right=rhs)) + "\n")

    (a, a_issues), (b, b_issues) = map(replay_inventory, (left, right))
    products = compare_programs(left, right)
    lhs, rhs = outputs[left.name], outputs[right.name]
    return dict(
        case_changes=len(changed), selected_delta=len(before.keys() ^ after.keys()),
        final_changes=sum((l or {}).get("final") != (r or {}).get("final") for _, l, r in changed),
        native_method_changes=None if methods is None else len(methods),
        eligible_shader_outputs=[len(lhs), len(rhs)], changed_shader_outputs=[r[0] for r in differences(lhs, rhs)],
        products=products, different_products=[r["name"] for r in products["changed"] if not r["equivalent"]],
        matched_sessions=sum((a & b).values()), left_sessions=sum(a.values()), right_sessions=sum(b.values()),
        left_recording_issues=a_issues, right_recording_issues=b_issues,
    )


def inspect_arm(root, name, plan, manifest, eligible):
    arm = root / "arms" / name
    result, run, protocol = [read(arm / f"{n}.json") for n in ("result", "run", "protocol")]
    variant = "pristine" if name == "pristine" else ("port" if "-port-" in name else "stock")
    ordered = name.endswith("-on")
    if result["name"] != name or result["variant"] != variant or result["ordered"] != ordered:
        raise ValueError(f"Incorrect result identity at {arm}")
    if protocol["revision"] != plan["source"]["commit"] or protocol["logical"] != plan["logical"]:
        raise ValueError(f"Different upstream revision or allocation at {arm}")
    if protocol["command"] != run["command"] or run["remaining_after_cleanup"] or run.get("supervisor_intervention"):
        raise ValueError(f"Invalid native invocation at {arm}")
    if (protocol["env"].get("SLANG_TOT_DEVICE_TRAIN") == "1") != (name == "calibration"):
        raise ValueError(f"Incorrect training state at {arm}")
    support = protocol["sdk_support"]
    if read(root / variant / "sdk-support.json") != support or "lib/slang-rt.lib" not in support:
        raise ValueError(f"Incomplete SDK support files at {arm}")
    if variant == "port" and protocol["history_sha256"] != plan["history_sha256"]:
        raise ValueError(f"Different scheduler history at {arm}")
    if ordered:
        control = read(arm.with_name(name.removesuffix("-on") + "-off") / "protocol.json")
        if protocol["manifest_sha256"] != digest(manifest):
            raise ValueError(f"Changed ordering manifest at {arm}")
        if protocol["runtime_binaries"] != control["runtime_binaries"] or support != control["sdk_support"]:
            raise ValueError(f"Unequal runtime binaries in pair at {arm}")
    if variant != "pristine":
        proof = audit(arm, manifest if ordered else None, reference_manifest=manifest)
        if ordered and (not proof["moved"] or proof["eligible"] != eligible):
            raise ValueError(f"Ordering did not cover the frozen manifest at {arm}")
        if proof["observed_peak_graphics_entries"] != result["cache"]["peak_graphics_entries"]:
            raise ValueError(f"Cache accounting disagrees at {arm}")
        result["order_proof"] = proof
        counts = Counter()
        for trace in (arm / "cache").glob("*.csv"):
            with trace.open(newline="") as stream:
                for _, action, api, *_ in csv.reader(stream):
                    if action == "create":
                        counts[int(api)] += 1
        result["creations_by_backend"] = dict(counts)
    start = run["launch_utc_ns"]
    return result, (start, start + round(run["verified_tree_empty_s"] * 1e9), name)


def verify_bundle(path):
    if path.stat().st_size >= 100 * 1024**2:
        raise ValueError(f"Archive exceeds the GitHub single-file limit at {path}")
    with ZipFile(path) as archive:
        members = json.loads(archive.read("contents.json"))
        if sorted(archive.namelist()) != sorted(["contents.json", *(m["path"] for m in members)]):
            raise ValueError(f"Archive member list differs at {path}")
        for member in members:
            with archive.open(member["path"]) as stream:
                if file_digest(stream, "sha256").hexdigest() != member["sha256"]:
                    raise ValueError(f"Archive member digest differs at {path}: {member['path']}")


def report(root, dest):
    dest.mkdir(exist_ok=True, parents=True)
    plan = read(root / "plan.json")
    manifest = root / "manifest.tsv"
    calibration = read(root / "manifest.tsv.json")
    groups = {path.lower().replace("\\", "/") for path in calibration.pop("files")}
    names = ("pristine", "calibration", *ORDER)
    arms_root = root / "arms"
    outputs = {name: shader_outputs(arms_root / name, groups) for name in names}
    save(root / "shader-outputs.json", outputs)
    runs, comparisons, intervals, archives = {}, {}, [], []
    for name in names:
        arm = arms_root / name
        runs[name], interval = inspect_arm(root, name, plan, manifest, len(groups))
        intervals.append(interval)
        controls = [] if name == "pristine" else ["pristine"]
        if name.endswith("-on"):
            controls.append(name.removesuffix("-on") + "-off")
        for control in controls:
            label = f"{control}-vs-{name}"
            comparisons[label] = compare(arms_root / control, arm, dest / f"{label}.jsonl.gz", outputs)
        files = [p for p in arm.rglob("*") if p.is_file() and p.name != "run.activity-live.jsonl"]
        archives.append(bundle(dest / f"{name}.zip", files, arm))
    intervals.sort()
    minimum_gap = min((b[0] - a[1]) / 1e9 for a, b in zip(intervals, intervals[1:]))
    if minimum_gap <= 0:
        raise ValueError("Measured intervals overlap")
    files = [root / n for n in ("source.json", "plan.json", "manifest.tsv", "manifest.tsv.json",
                                "shader-outputs.json", "history.json")]
    for variant in ("pristine", "stock", "port"):
        files.extend(root / variant / n for n in ("binaries.json", "sdk-support.json", "build.cmd", "build.log"))
        if variant != "pristine":
            files.append(root / variant / "applied.json")
    archives.append(bundle(dest / "inputs.zip", files, root))
    for record in archives:
        verify_bundle(dest / record["bundle"])
    canonical = Path(__file__).resolve().parents[1] / "slang-test-cpp/review"
    if dest == canonical / "tot-device-order":
        index_path = canonical / "verification/all-archives.json"
        index = read(index_path)
        index.update({f"{dest.name}/{rec['bundle']}": rec["sha256"] for rec in archives})
        index_path.write_text(json.dumps(dict(sorted(index.items())), indent=2) + "\n", encoding="utf-8")
    save(dest / "results.json", dict(runs=runs, comparisons=comparisons, calibration=calibration,
         archives=archives, intervals=intervals, minimum_gap_s=minimum_gap))
    write_measurements(dest, plan, runs, comparisons, calibration)
    subprocess.run([chart_python(), "-B", "-c",
        "from pathlib import Path; import sys; from tot_key_review import plot_utilization; "
        "plot_utilization(Path(sys.argv[1]), Path(sys.argv[2]))", root, dest],
        cwd=Path(__file__).resolve().parent, check=True)


def write_measurements(dest, plan, runs, comparisons, calibration):
    pristine = runs["pristine"]
    lines = ["# Full-suite device-key ordering on upstream Slang", "",
        f"Windows x64 Release at `{plan['source']['commit']}` on eight physical performance cores with eight "
        f"servers. The pristine control reported {pristine['cases']['unique']:,} cases in {pristine['wall_s']:.2f} s. "
        f"Calibration took {runs['calibration']['wall_s']:.2f} s and identified {calibration['eligible']:,} eligible "
        f"files among {calibration['total_discovered']:,} discovered, with {calibration['unique_sequences']} distinct "
        "graphics-key sequences. Every scored arm ran the full default selection.", "",
        "| Runner | Repeat | Normal → ordered seconds | Time reduction | Graphics creations | Peak cached graphics devices | Peak adapter VRAM GiB | Moved files | Different case histories / final verdicts |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    details = []
    means = []
    for variant, label in (("stock", "Upstream"), ("port", "Upstream + four patches")):
        for repeat in (1, 2):
            prefix = f"r{repeat}-{variant}"
            left, right = prefix + "-off", prefix + "-on"
            a, b = runs[left], runs[right]
            c = comparisons[left + "-vs-" + right]
            t, u = a["wall_s"], b["wall_s"]
            def pair(values):
                return " → ".join(map(str, values))
            counts = pair(r["cache"]["counts"]["graphics_create"] for r in (a, b))
            peak = pair(r["cache"]["peak_graphics_entries"] for r in (a, b))
            vram = pair(f"{r['vram']['peak_gib']:.2f}" if r["vram"]["peak_gib"] is not None else "unavailable"
                        for r in (a, b))
            lines.append(f"| {label} | {repeat} | {t:.2f} → {u:.2f} | {100*(1-u/t):+.2f}% | {counts} | "
                         f"{peak} | {vram} | {b['order_proof']['moved']} | {c['case_changes']} / {c['final_changes']} |")
            shares = []
            for run in (a, b):
                starts = run["order_proof"]["actual_starts"]["totals"]
                shares.append(f"{starts.get('adjacent_equal_sequence_ranks',0)}/{starts.get('adjacent_eligible_pairs',0)}")
            details.append(f"| {label} | {repeat} | {pair(shares)} | {pair(c['eligible_shader_outputs'])} | "
                           f"{len(c['changed_shader_outputs'])} | {c['matched_sessions']} / "
                           f"{c['left_sessions']} / {c['right_sessions']} | {len(c['different_products'])} |")
        normal, ordered = [mean(runs[f"r{i}-{variant}-{m}"]["wall_s"] for i in (1, 2)) for m in ("off", "on")]
        means.append(f"| {label} | {normal:.2f} | {ordered:.2f} | {ordered-normal:+.2f} | {100*(1-ordered/normal):+.2f}% |")
    lines += ["", "| Runner | Normal mean s | Ordered mean s | Ordered minus normal s | Time reduction |",
              "|---|---:|---:|---:|---:|", *means, "", "## Worker execution and retained outputs", "",
              "| Runner | Repeat | Consecutive eligible starts sharing a sequence, normal → ordered | Eligible shader outputs checked | Changed shader outputs | Matching / normal / ordered replay sessions | Changed non-equivalent executables |",
              "|---|---:|---|---:|---:|---|---:|", *details, "",
              "Consecutive starts are counted per coordinator thread. A whole file can dispatch several device keys. "
              "Each worker caches up to ten entries. The counts measure cache objects across direct workers. "
              "Peak adapter VRAM covers all processes on the GPU.", "",
              "[Per-run results and parity checks](results.json) · [Calibration, source, SDK and history identities](inputs.zip)", ""]
    (dest / "measurements.md").write_text("\n".join(lines), encoding="utf-8")


def plot_utilization(root, dest):
    from plot import draw
    from profile_run import cpu_bins

    for repeat in (1, 2):
        data, panels = {}, []
        for runner, title in (("stock", "Upstream"), ("port", "Upstream with four patches")):
            keys = []
            for series, order in (("A", "off"), ("B", "on")):
                key = f"r{repeat}-{runner}-{order}"
                arm = root / "arms" / key
                timing = read(arm / "run.json")
                data[key] = dict(workers=8, arm=series, elapsed_s=timing["parent_wall_s"],
                                 bins=cpu_bins(read(arm / "run.activity.json"), timing))
                keys.append(key)
            panels.append((8, keys, title))
        draw(data, panels, dest / f"utilization-r{repeat}.png",
             f"Windows Release default suite  /  eight physical cores and eight servers  /  five-second averages  /  repeat {repeat}",
             ("Normal", "Ordered"), ("Normal file order", "Device-key order"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "dest", "harness"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--plot-only", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness))
    from host_lock import local_experiment
    with local_experiment():
        if args.plot_only:
            plot_utilization(args.root, args.dest)
        else:
            report(args.root, args.dest)
