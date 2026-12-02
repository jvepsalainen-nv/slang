"""Audit the two corrected-runtime full suites against matched and originally published stock ledgers."""
import argparse
from collections import Counter
import hashlib
import gzip
import json
from pathlib import Path
import struct
import sys

from archive_evidence import bundle, digest
from ledger import ledger
from profile_run import cpu_bins
from results import compare_console_signals
from verify_measurements import executable_products


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def inspect_native(fixture, examples, references,
                   roots=(".slang-replays", ".slang-replays-test", ".slang-replays-fs-test")):
    rows = []
    for root in roots:
        for folder in sorted((fixture/root).iterdir()):
            if not folder.is_dir():
                continue
            stream = folder/"stream.bin"
            index = folder/"index.bin"
            data = index.read_bytes() if index.exists() else None
            size = stream.stat().st_size if stream.exists() else None
            issue = None
            offsets = []
            if size is None or data is None:
                issue = "missing stream or index"
            elif len(data) % 8:
                issue = "partial index entry"
            else:
                offsets = [n for n, in struct.iter_unpack("<Q", data)]
                if any(n >= size for n in offsets) or any(b <= a for a,b in zip(offsets,offsets[1:])):
                    issue = "offsets outside stream or out of order"
            hashes = (digest(stream) if stream.is_file() else None, digest(index) if index.is_file() else None)
            members = {p.relative_to(folder).as_posix():digest(p) for p in folder.rglob("*") if p.is_file()}
            normalized = members.copy()
            path = str(fixture/".slang-test-uniqueid-file.txt").encode("utf-8")
            blob_id = hashlib.sha1(path).hexdigest()
            member = "files/" + blob_id
            if (member in members and (folder/member).read_bytes() == path and stream.is_file()):
                raw = stream.read_bytes()
                if (b"MutableFileSystemProxy::getFileUniqueIdentity" in raw and raw.count(blob_id.encode())==1):
                    normalized.pop(member)
                    normalized["files/<fixture-file-identity>"] = hashlib.sha256(b"<fixture-file-identity>").hexdigest()
                    normalized["stream.bin"] = hashlib.sha256(raw.replace(blob_id.encode(),b"<fixture-file-identity>")).hexdigest()
            rows.append(dict(root=root, directory=folder.name, stream_bytes=size, offsets=offsets,
                             members=members, normalized_members=normalized,
                             stream_sha256=hashes[0], index_sha256=hashes[1], issue=issue,
                             known_damage=examples.get(hashes), isolated_case=references.get(hashes)))
    return rows


def inspect_arm(arm, examples, references):
    run = read(arm/"run.json")
    protocol = read(arm/"protocol.json")
    cases = ledger(arm)
    cpu = cpu_bins(read(arm/"run.activity.json"), run)
    replays = inspect_native(Path(protocol["fixture"]), examples, references)
    save(arm/"replay-sessions.json", replays)
    faults = []
    events = arm/"events.jsonl"
    event_kinds = Counter()
    committed = set()
    if events.exists():
        with events.open(encoding="utf-8") as stream:
            for e in map(json.loads, stream):
                event_kinds[e["event"]] += 1
                if e["event"] in ("shutdown_fault", "worker_fault", "output_error", "unresolved", "duplicate_final"):
                    faults.append(e)
                if e["event"] == "disposition":
                    committed.add(e["case"])
    return dict(arm=arm.name, wall_s=run["parent_wall_s"],
                mean_cores=(run["tree_kernel_cpu_s"]+run["tree_user_cpu_s"])/run["parent_wall_s"],
                seconds_at_7_6_cores=sum(b["seconds"] for b in cpu if b["cores"] >= 7.6),
                peak_tree_gib=run["peak_job_commit_bytes"]/2**30, exit=run["exit_code"],
                survivors_at_grace=run["survivors"], remaining_after_cleanup=run["remaining_after_cleanup"],
                supervisor_intervention=run.get("supervisor_intervention"), cases=read(arm/"cases-summary.json"),
                executable_sha256=protocol["executable_sha256"], dll_sha256=protocol["runtime_binaries"]["slang-compiler.dll"],
                recording_roots=Counter(r["root"] for r in replays), suffixed_recordings=sum(len(r["directory"])==32 for r in replays),
                structural_findings=[r for r in replays if r["issue"]],
                known_corruption=[r for r in replays if r["known_damage"]],
                isolated_signatures_found=Counter(r["isolated_case"] for r in replays if r["isolated_case"]),
                event_kinds=event_kinds, faults=faults,
                event_console_mismatch=sorted(committed.symmetric_difference(cases)) if events.exists() else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("evidence","old","harness","out"):
        parser.add_argument("--"+key, required=True, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0,str(args.harness))
    from host_lock import local_experiment
    here = Path(__file__).resolve().parent
    with local_experiment():
        known = read(here.parent/"slang-test-cpp/review/outputs/generated-fixture/primary-replay-matches.json")["examples"]
        examples = {(v["stream.bin"], v["index.bin"]): k for k,v in known.items()}
        reference = args.evidence/"matched-collision/fixed/reference"
        references = {(digest(d/"stream.bin"),digest(d/"index.bin")): r.name for r in reference.iterdir()
                      for d in (r/".slang-replays").iterdir()}
        if len(references) != 4:
            raise ValueError("Missing native session references")
        summary = {}
        for suite in ("generated", "default"):
            arms = [args.evidence/f"matched-{suite}-8-{name}" for name in ("stock","prototype")]
            historic = args.old/"paired"/f"{suite}-8-r1-stock"
            protocols = [read(arm/"protocol.json") for arm in arms]
            products = executable_products(here.parents[1])
            binaries = [p["runtime_binaries"] for p in protocols]
            changed = sorted(name for name in binaries[0].keys() | binaries[1].keys()
                             if binaries[0].get(name) != binaries[1].get(name))
            if set(changed) - products.keys():
                raise ValueError(f"{suite} arms used different runtime binaries")
            for arm, protocol in zip(arms, protocols):
                run = read(arm/"run.json")
                if (protocol["physical_cores"] != 8 or protocol["worker_ceiling"] != 8 or
                        protocol["gpu_ceiling"] != 8 or protocol["mask"] != "0xc03c03" or
                        run["job_affinity_mask"] != protocol["mask"] or run["remaining_after_cleanup"]):
                    raise ValueError(f"Unmatched resources or incomplete cleanup in {arm}")
            item = {"changed_sdk_test_products": {name:products[name] for name in changed}}
            with gzip.open(args.out/(suite+"-differences.jsonl.gz"), "wt", encoding="utf-8") as diffs:
                for name,arm in zip(("stock","prototype"), arms):
                    row = inspect_arm(arm, examples, references)
                    row["original_stock_comparison"] = compare_console_signals(historic,arm,diffs)
                    files = [arm/n for n in ("protocol.json","run.json","run.log","run.activity.json","run.workers.json",
                                             "cases.jsonl","cases-summary.json","replay-sessions.json","events.jsonl") if (arm/n).exists()]
                    row["archive"] = bundle(args.out/(arm.name+".zip"),files,arm)
                    item[name] = row
                item["matched_comparison"] = compare_console_signals(*arms,diffs)
                sessions = [read(arm/"replay-sessions.json") for arm in arms]
                for field in ("members","normalized_members"):
                    counts = [Counter((r["root"], tuple(sorted(r[field].items()))) for r in side) for side in sessions]
                    item[field+"_matched_recordings"] = (counts[0] & counts[1]).total()
                for arm,name in zip(arms,("stock","prototype")):
                    fixture = Path(read(arm/"protocol.json")["fixture"])
                    files = [p for root in (".slang-replays", ".slang-replays-test", ".slang-replays-fs-test")
                             for p in (fixture/root).rglob("*") if p.is_file()]
                    item[name]["recordings_archive"] = bundle(args.out/(arm.name+"-recordings.zip"),files,fixture)
            summary[suite] = item
        save(args.out/"full-suites.json", summary)


if __name__ == "__main__":
    main()
