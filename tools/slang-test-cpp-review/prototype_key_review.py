"""Verify and package standalone coordinator device-order comparisons."""
import json
from pathlib import Path
from statistics import mean
import subprocess

from archive_evidence import bundle, digest
from replay_trial_review import read, save
from tot_device_order import audit
from tot_key_review import compare, shader_outputs, verify_bundle
from tot_request_order import audit as request_audit


MODES = ("normal", "file", "fifo", "key")


def gpu_activity(arm):
    busy = [sample["nvidia"][0]["gpu_busy_percent"] for sample in read(arm / "run.workers.json")
            if sample.get("nvidia") and sample["nvidia"][0].get("gpu_busy_percent") is not None]
    return dict(adapter_samples=len(busy), mean_busy_percent=mean(busy) if busy else None,
                peak_busy_percent=max(busy) if busy else None)


def inspect(root, name, plan):
    arm = root / "arms" / name
    result, run, protocol = [read(arm / (k + ".json")) for k in ("result", "run", "protocol")]
    manifest = root / "manifest.tsv"
    mode = name.split("-")[-1]
    env = protocol["env"]
    expected_policy = mode if mode in ("fifo", "key") else "home"
    if (result["name"] != name or protocol["variant"] != "prototype" or
        protocol["order_mode"] != mode or protocol["logical"] != plan["logical"] or
        protocol["revision"] != plan["source"]["upstream"] or protocol["history_sha256"] != plan["history"] or
        env["SLANG_TOT_REQUEST_POLICY"] != expected_policy or env["SLANG_TOT_DEVICE_TRAIN"] != "1" or
        int(env["SLANG_TOT_REQUEST_OWNERS"]) != plan["owners"] or
        digest(Path(env["SLANG_TOT_REQUEST_MANIFEST"])) != plan["request_manifest"] or
        protocol["manifest_sha256"] != (plan["file_manifest"] if mode == "file" else None)):
        raise ValueError(f"Different experiment inputs in {arm}")
    cmd = protocol["command"]
    if (Path(cmd[0]).name != "slang-test-cpp.exe" or cmd != run["command"] or
        cmd[1:8] != ["-use-test-server", "-server-count", "8", "--cpp-schedule", "history",
                     "--cpp-history", str(root / "history.json")] or
        (len(cmd) != 8 and not name.startswith("smoke-"))):
        raise ValueError(f"Unexpected suite selection or coordinator in {arm}")
    if (run["remaining_after_cleanup"] or run["verified_tree_empty_s"] is None or
        run.get("supervisor_intervention") or protocol["mask"] != run["job_affinity_mask"] or
        run["coordinator_affinity_mask"] != protocol["mask"]):
        raise ValueError(f"Invalid allocation or process cleanup in {arm}")
    proof = audit(arm, manifest if mode == "file" else None, reference_manifest=manifest)
    if proof["observed_peak_graphics_entries"] != result["cache"]["peak_graphics_entries"]:
        raise ValueError(f"Inconsistent worker cache traces in {arm}")
    if mode == "file" and not name.startswith("smoke-"):
        if not proof["moved"] or proof["eligible"] != read(root/"manifest.tsv.json")["eligible"]:
            raise ValueError(f"Incomplete whole-file permutation in {arm}")
    result["file_order"] = proof
    result["sampled_gpu"] = gpu_activity(arm)
    result["request_order"] = request_audit(arm, root / "request-manifest.tsv")
    if result["request_order"] != read(arm / "request-audit.json"):
        raise ValueError(f"Recorded request audit differs from the native events at {arm}")
    return result


def write_measurements(dest, runs, comparisons):
    lines = ["# Device-key ordering in the independent C++ coordinator", "",
             "Windows Release default suite on eight physical performance cores with eight test servers. "
             "Each server retains its ten-entry device cache. Normal, File, FIFO and Key use the same binary and telemetry. The current prototype brackets those runs with its original executable.", "",
             "| Mode | Repeat | Elapsed s | Mean cores | Peak tree commit GiB | Graphics creations | "
             "Peak cached graphics devices | Sampled peak adapter VRAM GiB | Mean sampled GPU busy |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for mode in ("Current prototype", *MODES):
        names = ("current-before","current-after") if mode == "Current prototype" else (f"r1-{mode}", f"r2-{mode}")
        for repeat, name in enumerate(names, 1):
            row = runs[name]
            peak = row["vram"]["peak_gib"]
            vram = "unavailable" if peak is None else f"{peak:.2f}"
            busy = row["sampled_gpu"]["mean_busy_percent"]
            busy_text = "unavailable" if busy is None else f"{busy:.1f}%"
            lines.append(f"| {mode} | {repeat} | {row['wall_s']:.2f} | {row['mean_cores']:.2f} | "
                         f"{row['peak_gib']:.2f} | {row['cache']['counts']['graphics_create']} | "
                         f"{row['cache']['peak_graphics_entries']} | {vram} | {busy_text} |")
    lines += ["", "| Comparison | Mean control s | Mean treatment s | Change in mean elapsed | "
              "Case histories changed (R1/R2) | Shader outputs changed (R1/R2) |",
              "|---|---:|---:|---:|---:|---:|"]
    for a, b in (("current", "normal"), ("normal", "file"), ("normal", "fifo"), ("fifo", "key"),
                 ("normal", "key"), ("current", "key")):
        controls = ("current-before","current-after") if a == "current" else (f"r1-{a}",f"r2-{a}")
        treatments = (f"r1-{b}",f"r2-{b}")
        lhs, rhs = [mean(runs[name]["wall_s"] for name in pair) for pair in (controls, treatments)]
        pairs = [comparisons[f"{x}-vs-{y}"] for x,y in zip(controls,treatments)]
        lines.append(f"| {a} → {b} | {lhs:.2f} | {rhs:.2f} | {100*(rhs/lhs-1):+.2f}% | "
                     f"{pairs[0]['case_changes']}/{pairs[1]['case_changes']} | "
                     f"{len(pairs[0]['changed_shader_outputs'])}/{len(pairs[1]['changed_shader_outputs'])} |")
    lines += ["", "| Pair | Repeat | Native method changes | Shader outputs checked | Eligible argument multiset matched | "
              "Matched / left / right replay sessions | Non-equivalent native executables |",
              "|---|---:|---:|---:|---|---:|---:|"]
    for lhs,rhs in (("normal","file"),("fifo","key"),("normal","key")):
        for repeat in (1,2):
            left,right = f"r{repeat}-{lhs}",f"r{repeat}-{rhs}"
            c = comparisons[left+"-vs-"+right]
            matched = runs[left]["request_order"]["eligible_payload_multiset_sha256"] == runs[right]["request_order"]["eligible_payload_multiset_sha256"]
            lines.append(f"| {lhs} → {rhs} | {repeat} | {c['native_method_changes']} | "
                         f"{c['eligible_shader_outputs'][0]:,} / {c['eligible_shader_outputs'][1]:,} | "
                         f"{'yes' if matched else 'no'} | {c['matched_sessions']} / {c['left_sessions']} / {c['right_sessions']} | "
                         f"{len(c['different_products'])} |")
    lines += ["", "| Mode | Repeat | Eligible requests | Confirmed native keys | Worker migrations | "
              "Cross-file pairs overtaken in the queue | Pairs also reversed at pipe write | Same key as previous acknowledged request |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for mode in MODES:
        for repeat in (1, 2):
            proof = runs[f"r{repeat}-{mode}"]["request_order"]
            metrics = proof["metrics"]
            lines.append(f"| {mode} | {repeat} | {proof['eligible_requests']} | "
                         + " | ".join(str(metrics.get(field, 0)) for field in
                                      ("confirmed_native_descriptors", "migrations", "ready_pairs_overtaken",
                                       "actual_write_start_pairs_reversed", "last_acknowledged_key_matches")) + " |")
    lines += ["", "Normal uses the existing history scheduler. File sorts eligible file positions by their "
              "calibrated key sequences. FIFO and key both lease workers for eligible individual render calls. "
              "Comparing these two modes measures the incremental effect of key preference. "
              "Adapter memory samples include other processes using the GPU.", "",
              "[Results and workload checks](results.json) · [Frozen trial inputs](inputs.zip)", ""]
    (dest / "measurements.md").write_text("\n".join(lines), encoding="utf-8")


def plot_results(root, dest):
    from plot import draw
    from profile_run import cpu_bins
    labels = {"normal":"Home worker", "file":"Whole-file order", "fifo":"Request FIFO",
              "key":"Request key order", "current":"Current prototype"}
    for a, b in (("normal", "file"), ("fifo", "key"), ("current", "key")):
        data, panels = {}, []
        for repeat in (1, 2):
            keys = []
            for label, mode in zip(("A", "B"), (a, b)):
                key = ("current-before" if repeat == 1 else "current-after") if mode == "current" else f"r{repeat}-{mode}"
                arm = root / "arms" / key
                run = read(arm / "run.json")
                data[key] = dict(workers=8, arm=label, elapsed_s=run["parent_wall_s"],
                                 bins=cpu_bins(read(arm / "run.activity.json"), run))
                keys.append(key)
            panels.append((8, keys, f"Repeat {repeat}"))
        draw(data, panels, dest / f"utilization-{a}-{b}.png",
             "Independent C++ coordinator  /  Windows Release default suite  /  eight physical cores and eight servers",
             (labels[a], labels[b]), (labels[a], labels[b]))


def report(root, prior):
    canonical = Path(__file__).resolve().parents[1] / "slang-test-cpp/review"
    dest = canonical / "prototype-device-order"
    dest.mkdir(exist_ok=True, parents=True)
    plan = read(root / "plan.json")
    groups = {p.lower().replace("\\", "/") for p in read(root / "manifest.tsv.json")["files"]}
    full = [f"r{repeat}-{mode}" for repeat, mode in plan["order"]]
    names = [*("smoke-" + mode for mode in MODES), *full]
    pristine = prior / "arms/pristine"
    runs, comparisons, archives = {}, {}, []
    outputs = {"pristine": shader_outputs(pristine, groups)}
    for name in names:
        arm = root / "arms" / name
        runs[name] = inspect(root, name, plan)
        outputs[name] = shader_outputs(arm, groups)
        if name != names[0]:
            control = read(root / "arms" / names[0] / "protocol.json")
            protocol = read(arm / "protocol.json")
            if any(control[k] != protocol[k] for k in ("runtime_binaries", "sdk_support")):
                raise ValueError(f"SDK mismatch in {arm}")
        files = [p for p in arm.rglob("*") if p.is_file() and p.name != "run.activity-live.jsonl"]
        archives.append(bundle(dest / f"{name}.zip", files, arm))
    for name in ("current-before", "current-after"):
        arm = root / "arms" / name
        protocol = read(arm / "protocol.json")
        runs[name] = read(arm / "result.json")
        runs[name]["sampled_gpu"] = gpu_activity(arm)
        normal = read(root / "arms/r1-normal/protocol.json")
        runner = "slang-test-cpp.exe"
        hashes = dict(protocol["runtime_binaries"])
        expected = dict(normal["runtime_binaries"])
        source_hash = hashes.pop(runner)
        expected.pop(runner)
        if (hashes != expected or source_hash != read(root/"current/binaries.json")[runner] or
            protocol["sdk_support"] != normal["sdk_support"] or protocol["history_sha256"] != plan["history"] or
            protocol["logical"] != plan["logical"] or protocol["command"][1:] != normal["command"][1:] or
            "SLANG_TOT_REQUEST_POLICY" in protocol["env"] or "SLANG_TOT_DEVICE_TRAIN" in protocol["env"]):
            raise ValueError(f"Incorrect current prototype reference in {arm}")
        outputs[name] = shader_outputs(arm, groups)
        files = [p for p in arm.rglob("*") if p.is_file() and p.name != "run.activity-live.jsonl"]
        archives.append(bundle(dest / f"{name}.zip", files, arm))
        comparisons[f"pristine-vs-{name}"] = compare(pristine, arm, dest/f"pristine-vs-{name}.jsonl.gz", outputs)
    for name in names:
        prefix, mode = name.split("-")
        controls = [pristine] if name in full else []
        if name in full:
            controls.append(root / "arms" / ("current-before" if prefix == "r1" else "current-after"))
        if mode != "normal":
            controls.append(root / "arms" / (prefix + "-normal"))
        if mode == "key":
            controls.append(root / "arms" / (prefix + "-fifo"))
        for arm in controls:
            label = arm.name + "-vs-" + name
            comparisons[label] = compare(arm, root / "arms" / name, dest / (label + ".jsonl.gz"), outputs)
    save(root / "shader-outputs.json", outputs)
    inputs = [p for p in root.iterdir() if p.is_file()]
    inputs.extend(root / variant / n for variant in ("prototype", "current") for n in ("sdk-support.json", "binaries.json"))
    archives.append(bundle(dest / "inputs.zip", inputs, root))
    controls = root / "controls"
    records = {arm.name:read(arm/"control-result.json") for arm in controls.iterdir() if arm.is_dir() and (arm/"control-result.json").exists()}
    if set(records) != {"cancel-held","kill-before-send"} or not all(r["all_workers_exited"] for r in records.values()):
        raise ValueError("Missing or incomplete cancellation or worker replacement evidence")
    control_files = [p for name in records for p in (controls/name).rglob("*") if p.is_file()]
    archives.append(bundle(dest/"supervisor-controls.zip", control_files, controls))
    for record in archives:
        verify_bundle(dest / record["bundle"])
    index_path = canonical / "verification/all-archives.json"
    index = read(index_path)
    index.update({f"{dest.name}/{r['bundle']}": r["sha256"] for r in archives})
    index_path.write_text(json.dumps(dict(sorted(index.items())), indent=2) + "\n", encoding="utf-8")
    for name in full:
        prefix = name.split("-")[0]
        home = runs[prefix+"-normal"]["request_order"]
        row = runs[name]["request_order"]
        if row["eligible_payload_multiset_sha256"] != home["eligible_payload_multiset_sha256"]:
            runs[name]["different_eligible_payloads"] = True
    save(dest / "results.json", dict(runs=runs, comparisons=comparisons, archives=archives, supervisor_controls=records))
    write_measurements(dest, runs, comparisons)
    bundled = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
    subprocess.run([bundled, "-B", "-c",
        "from pathlib import Path; import sys; from prototype_key_review import plot_results; "
        "from stock_port_core_plot import exclusive_intervals; from replay_trial_review import save; "
        "root, dest = map(Path, sys.argv[1:]); "
        "save(dest/'exclusive-intervals.json', exclusive_intervals(root.parent/'stock-ports-default-core-sweep', "
        "root.parent/'stock-ports', root.parent/'rollout-corrections')); plot_results(root, dest)", root, dest],
        check=True, cwd=Path(__file__).resolve().parent)
