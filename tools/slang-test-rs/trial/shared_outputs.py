"""Find overlapping native compiler requests naming the same explicit output in Rust event ledgers."""
import argparse
from collections import defaultdict
import json
import ntpath
from pathlib import Path


def audit(events):
    files = {}
    writers = defaultdict(set)
    active = defaultdict(dict)
    outputs_by_request = {}
    overlaps = []
    with events.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            kind = row["event"]
            if kind == "manifest":
                files[row["case"]] = row["file"]
                continue
            if kind not in ("dispatch", "rpc"):
                continue
            request = row["pid"], row["ordinal"]
            if kind == "rpc":
                for path in outputs_by_request.pop(request, ()):
                    del active[path][request]
                continue
            if row["method"] != "tool" or row["params"]["toolName"] != "slangc":
                continue
            args = row["params"]["args"]
            # The Windows trial compares paths relative to a single fixture per invocation.
            paths = {ntpath.normcase(ntpath.normpath(path)).replace("\\", "/")
                     for flag, path in zip(args, args[1:]) if flag == "-o" and path != "-"}
            case = row["case"]
            for path in sorted(paths):
                writers[path].add(files[case])
                for other, previous_case in active[path].items():
                    if files[case] != files[previous_case]:
                        overlaps.append(dict(path=path, cases=[previous_case, case],
                                             requests=[list(other), list(request)]))
                active[path][request] = case
            if paths:
                outputs_by_request[request] = paths
    if outputs_by_request:
        raise ValueError(f"{events} has unfinished compiler requests with explicit outputs")
    return dict(shared_paths={p: sorted(owners) for p, owners in sorted(writers.items()) if len(owners) > 1},
                overlaps=overlaps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.events), indent=2))
