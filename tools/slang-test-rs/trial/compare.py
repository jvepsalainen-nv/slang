"""Reconcile native console verdicts with the Rust event ledger. Repeated IDs stay visible."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

NATIVE = re.compile(r"^(passed|FAILED|failed\(expected\)|ignored) test: '(.+?)'(?:\s|$)")
PENDING = re.compile(r"^failed\(pending retry\) '(.+?)'")
STATES = {"passed": "passed", "FAILED": "failed", "failed(expected)": "expected-failure", "ignored": "ignored"}

def compare(log, events, out):
    finals, first, manifests, attempts, native, native_first = (defaultdict(list) for _ in range(6))
    faults, parse_errors = [], []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        line = re.sub(r"\x1b\[[0-9;]*m", "", line)
        # Native workers share stdout and stderr. A diagnostic prefix may precede another worker's verdict.
        line = re.sub(r"^(?:\[[^\]\r\n]+\] )+(?=(?:passed|FAILED|failed\(|ignored))", "", line)
        line = re.sub(r"^\[[^\]]+\] expected exit code \d+, but the exit code is \d+(?=(?:passed|FAILED|failed\(|ignored))", "", line)
        line = re.sub(r"^\[[^\]]+\] retrying once on a freshly spawned test server; a second loss will be reported against this test(?=(?:passed|FAILED|failed\(|ignored))", "", line)
        p = PENDING.match(line)
        if p:
            native_first[p[1]].append("failed")
        m = NATIVE.match(line)
        if m:
            native[m[2]].append(STATES[m[1]])
    with events.open(encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            kind = e["event"]
            if kind == "manifest":
                manifests[e["case"]].append(e)
            elif kind == "final":
                finals[e["case"]].append(e)
            elif kind == "attempt":
                attempts[e["case"]].append(e["status"])
            elif kind == "discovery_error":
                parse_errors.append(e)
            elif kind == "transport_failure" or kind == "rpc" and e["error"]:
                faults.append(e)
    issues = Counter()
    keys = sorted(set(manifests) | set(native) | set(native_first) | set(finals))
    with out.with_suffix(".jsonl").open("w", encoding="utf-8") as f:
        for key in keys:
            a = native[key]
            b = [v["status"] for v in finals[key]]
            af = (native_first.get(key) or a or [None])[0]
            bf = (attempts.get(key) or [None])[0]
            flags = []
            if not a: flags.append("missing-native-final")
            if not manifests.get(key): flags.append("missing-rust-manifest")
            if not b: flags.append("missing-rust-final")
            if len(b)>1 or len(manifests.get(key, []))>1: flags.append("duplicate-rust")
            if len(a)>1: flags.append("repeated-native-report")
            if a and b and a[-1]!=b[-1]: flags.append("final-verdict")
            if af!=bf: flags.append("first-verdict")
            issues.update(flags)
            f.write(json.dumps(dict(case=key, native=a, native_first=af, rust=b,
                rust_attempts=attempts.get(key, []), flags=flags,
                command=(manifests.get(key) or [{}])[0].get("command"),
                rust_reason=(finals.get(key) or [{}])[0].get("reason","")[:1600]))+"\n")
    summary=dict(native_final_ids=sum(bool(v) for v in native.values()),rust_manifest_ids=sum(bool(v) for v in manifests.values()),
        rust_final_ids=sum(bool(v) for v in finals.values()),union=len(keys),
        native=dict(Counter(v[-1] for v in native.values() if v)),
        rust=dict(Counter(v[-1]["status"] for v in finals.values() if v)),issues=dict(issues),
        native_pending_reports=sum(map(len,native_first.values())),rust_attempts=sum(map(len,attempts.values())),
        transport_faults=faults,discovery_errors=parse_errors)
    out.with_suffix(".json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in summary.items() if k not in ("transport_faults","discovery_errors")}))
    return summary

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("log","events","out"): p.add_argument(arg,type=Path)
    a=p.parse_args()
    compare(a.log,a.events,a.out)
