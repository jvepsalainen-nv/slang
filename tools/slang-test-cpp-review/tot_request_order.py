"""Install and audit the Windows native independent-coordinator request-order experiment."""

import argparse
from collections import Counter, defaultdict, deque
import csv
import hashlib
import json
from pathlib import Path
import shutil

from tot_device_order import CPP_HEADER, GRAPHICS, replace

HEADER = CPP_HEADER.parent.parent / "tot-request-order/request-order.h"


def install(tree):
    dest = tree / "tools/slang-test-cpp"
    if not (tree / "tools/slang-test/device-order.h").is_file():
        raise ValueError("Install the file-order/renderer observation overlay first")
    if (dest / "request-order.h").exists():
        raise ValueError(f"Existing request-order overlay at {tree}")
    worker = (dest / "worker.cpp").read_text(encoding="utf-8")
    coord = (dest / "coordinator.cpp").read_text(encoding="utf-8")
    if "DeviceOrder::apply(files" not in coord:
        raise ValueError("Missing independent file-order hook")
    for old, new in (
        ('#include "trace.h"', '#include "request-order.h"\n#include "trace.h"'),
        (
            "    deviceLimit = slots;",
            "    if (!RequestOrder::configure(slots, options.explicitTestOrder || options.shuffleTests))\n"
            "        return SLANG_E_INVALID_ARG;\n    deviceLimit = slots;",
        ),
        (
            "            artifacts().products.clear();\n            Index i = 0;",
            "            RequestOrder::Group requestGroup(slot, work.group.path.getBuffer(), context.isRetry, context.stopSchedulingTests);\n"
            "            artifacts().products.clear();\n            Index i = 0;",
        ),
    ):
        coord = replace(coord, old, new)
    grace = """    slot.shutdownGrace = std::min(
        std::chrono::milliseconds(context.connectionTimeOutInMs),
        std::chrono::milliseconds(30000));"""
    for old, new in (
        ('#include "trace.h"', '#include "request-order.h"\n#include "trace.h"'),
        ("Slot& currentSlot()", "Slot& slotAt(size_t i)"),
        ("    size_t i = size_t(slangTestThreadIndex);\n", ""),
        ("    Slot& slot = currentSlot();\n" + grace + "\n", ""),
        (
            "    if (mode == SpawnType::UseFullyIsolatedTestServer)\n        retire(slot);",
            "    RequestOrder::Lease lease(slangTestThreadIndex, name,\n"
            "        mode == SpawnType::UseTestServer && !context.isRetry, params, context.stopSchedulingTests);\n"
            "    auto cancelledResult = [&]() {\n"
            "        infrastructureFailure();\n"
            '        reporter->message(TestMessageType::RunError, "request cancelled before worker write");\n'
            "        return SLANG_FAIL;\n    };\n"
            '    if (lease.cancelled("after_grant")) return cancelledResult();\n'
            "    Slot& slot = slotAt(size_t(lease.physical()));\n" + grace + "\n"
            "    if (mode == SpawnType::UseFullyIsolatedTestServer)\n        retire(slot);",
        ),
        (
            '    WireTiming& timing)\n{\n    stage = "write";',
            """    WireTiming& timing,
    RequestOrder::Lease& lease)
{
    stage = "write";
    if (lease.cancelled("wire")) return Fault::Cancelled;""",
        ),
        (
            "    timing.writeEnd = std::chrono::steady_clock::now();",
            "    timing.writeEnd = std::chrono::steady_clock::now();\n"
            "    if (status == IoStatus::Ok) lease.testAfterWrite();",
        ),
        (
            '                trace("dispatch", event);',
            "                lease.testBeforeSend(slot.worker->pid(), replay);\n"
            '                if (lease.cancelled("before_dispatch")) return cancelledResult();\n'
            '                trace("dispatch", event);',
        ),
        (
            "exchange(*slot.worker, deadline, packet, id, output, stage, detail, timing);",
            "exchange(*slot.worker, deadline, packet, id, output, stage, detail, timing, lease);\n"
            '                if (fault == Fault::Cancelled && !timing.writeBytes && lease.cancelled("wire"))\n'
            "                    return cancelledResult();",
        ),
        (
            '            {"slot", slangTestThreadIndex},',
            '            {"slot", slangTestThreadIndex},\n'
            '            {"physical_slot", lease.physical()},\n            {"request_ticket", lease.ticket()},',
        ),
        (
            '            {"write_bytes", writeBytes},',
            '            {"write_start_ns", std::chrono::duration_cast<std::chrono::nanoseconds>(\n'
            '                 start.time_since_epoch()).count()},\n            {"write_bytes", writeBytes},',
        ),
        (
            '                trace("injected_loss_after_ack", event);\n            }\n            return SLANG_OK;',
            '                trace("injected_loss_after_ack", event);\n            }\n'
            "            lease.acknowledged(output.resultCode == 0 && slot.worker != nullptr);\n"
            "            return SLANG_OK;",
        ),
    ):
        worker = replace(worker, old, new)
    # Validate all anchors before modifying the private staged target.
    shutil.copyfile(HEADER, dest / "request-order.h")
    (dest / "worker.cpp").write_text(worker, encoding="utf-8")
    (dest / "coordinator.cpp").write_text(coord, encoding="utf-8")


def observed(arm):
    for path in sorted((arm / "keys").glob("*.tsv")):
        pid = int(path.name.split("-")[0])
        with path.open(encoding="ascii", newline="") as stream:
            for (
                f,
                c,
                private,
                api,
                v,
                ray,
                profile,
                flags,
                matrix,
                nvapi,
                dx,
            ) in csv.reader(stream, delimiter="\t"):
                key = (
                    int(api),
                    int(v),
                    int(ray),
                    bytes.fromhex(profile).decode(),
                    int(flags),
                    int(matrix),
                    int(nvapi),
                    int(dx),
                )
                yield pid, f, c, bool(int(private)), key


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sidecar(path):
    return path.with_suffix(path.suffix + ".json")


def calibrate(arm, frozen, output):
    meta = json.loads(sidecar(frozen).read_text(encoding="utf-8"))
    if meta["manifest_sha256"] != sha(frozen):
        raise ValueError("File eligibility manifest digest mismatch")
    files = {
        line.split("\t")[0] for line in frozen.read_text(encoding="ascii").splitlines()
    }
    seen = defaultdict(set)
    calls = Counter()
    for _, f, c, private, key in observed(arm):
        if f in files and key[0] in GRAPHICS:
            seen[f, c, key[0]].add((private, key))
            calls[f, c, key[0]] += 1
    unique = {
        identity: next(iter(keys))[1]
        for identity, keys in seen.items()
        if len(keys) == 1 and not next(iter(keys))[0]
    }
    if not unique:
        raise ValueError("No unambiguous public-session graphics descriptors")
    ranks = {key: i for i, key in enumerate(sorted(set(unique.values())))}
    output.parent.mkdir(exist_ok=True, parents=True)
    lines = [
        f"{f}\t{c}\t{api}\t{ranks[key]}\n"
        for (f, c, api), key in sorted(unique.items())
    ]
    data = "".join(lines).encode("ascii")
    if output.exists() and output.read_bytes() != data:
        raise ValueError(
            f"Refusing to overwrite a different frozen manifest at {output}"
        )
    output.write_bytes(data)
    info = dict(
        rows=len(unique),
        files=len({row[0] for row in unique}),
        training_observations=sum(calls.values()),
        unique_keys=len(ranks),
        ambiguous_or_private_rows=len(seen) - len(unique),
        file_manifest_sha256=sha(frozen),
        request_manifest_sha256=sha(output),
        descriptors=list(ranks),
    )
    sidecar(output).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return {k: v for k, v in info.items() if k != "descriptors"}


def audit(arm, manifest):
    info = json.loads(sidecar(manifest).read_text(encoding="utf-8"))
    if sha(manifest) != info["request_manifest_sha256"]:
        raise ValueError("Request manifest digest mismatch")
    ranks = {tuple(key): i for i, key in enumerate(info["descriptors"])}
    real = defaultdict(deque)
    for pid, f, c, private, key in observed(arm):
        if key[0] in GRAPHICS:
            real[
                pid, bytes.fromhex(f).decode(), bytes.fromhex(c).decode(), key[0]
            ].append(-2 if private else ranks.get(key, -1))
    ready, picks, starts, acknowledgments = {}, {}, {}, set()
    inflight, config, payloads = {}, {}, Counter()
    metrics, invalid = Counter(), []
    with (arm / "events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            e = json.loads(line)
            kind = e["event"]
            if kind == "request_config":
                config = e
            elif kind == "request_ready":
                t = e["ticket"]
                if t in ready:
                    invalid.append(f"Duplicate ready ticket {t}")
                ready[t] = e
                payloads[
                    json.dumps(
                        [e["group"], e["case"], e["args"]], separators=(",", ":")
                    )
                ] += 1
            elif kind == "request_pick":
                t = e["ticket"]
                if t not in ready or t in picks:
                    invalid.append(f"Unmatched or duplicate selection {t}")
                picks[t] = e
            elif kind == "dispatch":
                lane = e["physical_slot"]
                if lane in inflight:
                    invalid.append(f"Overlapping RPC on physical lane {lane}")
                inflight[lane] = e["request"]
                t = e["request_ticket"]
                if t in ready:
                    r = ready[t]
                    if (
                        lane != picks[t]["physical"]
                        or e["slot"] != r["home"]
                        or e["case"] != r["case"]
                    ):
                        invalid.append(f"Physical or logical owner mismatch {t}")
                    if e["replay"]:
                        metrics["eligible_transport_replays"] += 1
                elif lane != e["slot"]:
                    invalid.append(
                        f"Unclassified request migrated lanes {e['request']}"
                    )
            elif kind in ("ack", "worker_fault"):
                lane = e["physical_slot"]
                if inflight.get(lane) == e["request"]:
                    del inflight[lane]
                elif kind == "ack":
                    invalid.append(f"Acknowledged without dispatch {e['request']}")
                t = e["request_ticket"]
                if t not in ready:
                    continue
                if e.get("write_start_ns"):
                    starts.setdefault(t, e["write_start_ns"])
                if kind == "ack":
                    acknowledgments.add(t)
                    r = ready[t]
                    observed_keys = real[e["pid"], r["group"], r["case"], r["api"]]
                    if not observed_keys:
                        invalid.append(
                            f"No renderer descriptor for acknowledged ticket {t}"
                        )
                    elif observed_keys.popleft() != r["key"]:
                        invalid.append(
                            f"Predicted vs observed native descriptor mismatch {t}"
                        )
                    else:
                        metrics["confirmed_native_descriptors"] += 1
    if (
        not config
        or not ready
        or set(ready) != set(picks)
        or set(ready) != acknowledgments
        or inflight
    ):
        invalid.append(
            "Missing broker configuration, eligible work, dispatch completion or acknowledgement"
        )
    last_group = {}
    wait_times = []
    for t, p in picks.items():
        r = ready[t]
        wait_times.append(p["wait_us"])
        if p["last_key"] == r["key"] and last_group.get(p["physical"]) != r["group"]:
            metrics["cross_file_last_key_matches"] += 1
        last_group[p["physical"]] = r["group"]
        metrics["migrations"] += p["physical"] != r["home"]
        metrics["last_acknowledged_key_matches"] += p["last_key"] == r["key"]
        metrics["picks_with_cross_file_overtake"] += bool(p["overtaken"])
        metrics["multiple_eligible_ready_picks"] += p["ready_eligible"] >= 2
        metrics["max_skipped"] = max(metrics["max_skipped"], p["skipped"])
        if p["skipped"] > config["max_bypass"]:
            invalid.append(f"Exceeded fairness budget {t}")
        for old in p["overtaken"]:
            if (
                old >= t
                or ready[old]["group"] == r["group"]
                or config["policy"] != "key"
            ):
                invalid.append(f"Invalid cross-file ready-order overtake {old}/{t}")
            metrics["ready_pairs_overtaken"] += 1
            if t in starts and old in starts:
                metrics["actual_write_start_pairs_reversed"] += starts[t] < starts[old]
    payload_hash = hashlib.sha256(
        json.dumps(sorted(payloads.items())).encode()
    ).hexdigest()
    wait_times.sort()
    waits = {}
    if wait_times:
        waits = dict(median_us=wait_times[(len(wait_times)-1)//2],
                     p95_us=wait_times[(95*len(wait_times)+99)//100-1], max_us=wait_times[-1],
                     total_thread_s=sum(wait_times)/1e6)
    return dict(
        policy=config.get("policy"),
        owners=config.get("owners"),
        window_us=config.get("window_us"),
        eligible_requests=len(ready),
        eligible_files=len({r["group"] for r in ready.values()}),
        eligible_payload_multiset_sha256=payload_hash,
        ready_to_grant=waits,
        metrics=dict(metrics),
        errors=invalid,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action, names in (
        ("install", ["tree"]),
        ("calibrate", ["arm", "frozen", "output"]),
        ("audit", ["arm", "manifest"]),
    ):
        p = subs.add_parser(action)
        for name in names:
            p.add_argument(name, type=Path)
    args = vars(parser.parse_args())
    action = args.pop("action")
    result = globals()[action](**args)
    if result is not None:
        print(json.dumps(result, indent=2))
        if result.get("errors"):
            raise SystemExit(1)
