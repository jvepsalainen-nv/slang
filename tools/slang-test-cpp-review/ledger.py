"""Extract observed native attempts and compare IDs, first signals and final signals."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

VERDICT = re.compile(r"(passed test:|FAILED test:|failed\(expected\) test:|ignored test:|failed\(pending retry\)) '(.+?)'(?:\s|$)")
STATES = {"passed test:": "pass", "FAILED test:": "fail", "failed(expected) test:": "expected-fail",
          "ignored test:": "ignored", "failed(pending retry)": "pending-failure"}

def reporter_text(line):
    # Worker stderr can quote a test verdict. The supervisor wraps these bytes in
    # one JSON object. Preserve any adjacent native reporter output on the same line.
    prefix = "test-server stderr "
    start = line.find(prefix)
    if start < 0:
        return line
    pieces = []
    keep = 0
    decoder = json.JSONDecoder()
    while start >= 0:
        payload = start + len(prefix)
        try:
            data, end = decoder.raw_decode(line, payload)
        except (ValueError, RecursionError):
            end = payload
        else:
            if (isinstance(data, dict) and isinstance(data.get("text"), str)
                    and isinstance(data.get("pid"), int) and isinstance(data.get("omitted_bytes"), int)):
                pieces.append(line[keep:start])
                keep = end
        start = line.find(prefix, end)
    pieces.append(line[keep:])
    return " ".join(pieces)

def ledger(directory):
    observed = defaultdict(list)
    for line in (directory / "run.log").read_text(encoding="utf-8", errors="replace").split("\n"):
        # A concurrent native diagnostic can end immediately before a console result.
        for match in VERDICT.finditer(reporter_text(line)):
            observed[match[2]].append(STATES[match[1]])
    rows = {}
    counts = Counter()
    with (directory / "cases.jsonl").open("w", encoding="utf-8") as stream:
        for name, signals in sorted(observed.items()):
            finals = [v for v in signals if v != "pending-failure"]
            first = "fail" if signals[0] == "pending-failure" else signals[0]
            row = dict(case=name, first=first, final=finals[-1] if finals else None,
                       reports=signals, final_reports=len(finals))
            rows[name] = row
            counts[row["final"]] += 1
            stream.write(json.dumps(row) + "\n")
    summary = dict(unique=len(rows), final_counts=dict(counts),
                   missing_final=sum(v["final_reports"] == 0 for v in rows.values()),
                   repeated_final=sum(v["final_reports"] > 1 for v in rows.values()))
    (directory / "cases-summary.json").write_text(json.dumps(summary, indent=2))
    print(directory.name, summary)
    return rows

def compare(stock, trial):
    baseline, candidate = ledger(stock), ledger(trial)
    with (trial / "differences.jsonl").open("w", encoding="utf-8") as stream:
        counts = Counter()
        for name in sorted(baseline.keys() | candidate.keys()):
            a, b = baseline.get(name), candidate.get(name)
            reasons = []
            if not a or not b:
                reasons.append("missing-stock" if not a else "missing-prototype")
            else:
                reasons += [f for f in ("first", "final", "final_reports") if a[f] != b[f]]
                if b["final_reports"] != 1:
                    reasons.append("prototype-final-count")
            if reasons:
                counts.update(reasons)
                stream.write(json.dumps(dict(case=name, stock=a, prototype=b, reasons=reasons)) + "\n")
    (trial / "differences.json").write_text(json.dumps(counts, indent=2))
    return counts

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stock", type=Path)
    p.add_argument("trial", nargs="?", type=Path)
    args = p.parse_args()
    if args.trial:
        print(compare(args.stock, args.trial))
    else:
        ledger(args.stock)
