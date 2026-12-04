"""Draw the three-runner comparison at five matched core counts and verify independent suite intervals."""

import argparse
from pathlib import Path

from profile_run import cpu_bins
from replay_trial_review import read, save
from stock_port_core_review import SIDES, directories


def exclusive_intervals(root, ports, corrected, additional_arm_roots=()):
    root = root.resolve()
    intervals = []
    seen = set()
    gpu = root.parent / "gpu-worker-placement"
    for base, pattern in (
        (root, "arms/*/run.json"),
        (root, "odd-sized-buffer-control/*/run.json"),
        (root, "debug-callback-control/*/run.json"),
        (root.parent, "external-process-wait/*/run.json"),
        (root.parent, "external-process-wait/output-control/*/run.json"),
        (root.parent, "external-process-wait/ci/*/arms/*/run.json"),
        (root.parent, "release-ci-output-recheck/arms/*/run.json"),
        (root.parent, "tot-key-*/arms/*/run.json"),
        (root.parent, "prototype-key-*/arms/*/run.json"),
        (ports, "arms/*/run.json"),
        (corrected, "arms/*/*/run.json"),
        (gpu, "arms/*/run.json"),
        (gpu, "cache-probe/round-*/job.json"),
        (gpu, "key-order/**/job.json"),
        *((base, "arms/*/run.json") for base in additional_arm_roots),
    ):
        for path in base.glob(pattern):
            path = path.resolve()
            if path in seen:
                continue
            seen.add(path)
            r = read(path)
            if r["remaining_after_cleanup"] or r["verified_tree_empty_s"] is None:
                raise ValueError(f"Unverified process-tree cleanup at {path}")
            arm = path.parent
            if arm.is_relative_to(root.parent):
                arm = arm.relative_to(root.parent)
            intervals.append(
                dict(
                    arm=arm.as_posix(),
                    launch_ns=r["launch_utc_ns"],
                    empty_ns=r["launch_utc_ns"] + round(r["verified_tree_empty_s"] * 1e9),
                )
            )
    intervals.sort(key=lambda i: i["launch_ns"])
    gap = min((b["launch_ns"] - a["empty_ns"]) / 1e9 for a, b in zip(intervals, intervals[1:]))
    if gap <= 0:
        raise ValueError(f"Concurrent timing intervals, gap {gap}s")
    return dict(minimum_gap_s=gap, runs=intervals)


def run(root, ports, corrected, dest):
    from plot import draw

    manifest = read(root / "plan.json")
    save(dest / "exclusive-intervals.json", exclusive_intervals(root, ports, corrected))
    for cfg in ("Release", "Debug"):
        data, panels = {}, []
        for n in (1, 2, 4, 8, 16):
            keys = []
            for arm, side in zip("ABC", SIDES, strict=True):
                directory = directories(root, cfg, n)[side]
                metric, protocol = read(directory / "run.json"), read(directory / "protocol.json")
                if (
                    protocol["logical"] != manifest["logical"][str(n)]
                    or protocol["server_limit"] != n
                ):
                    raise ValueError(directory)
                key = arm + str(n)
                keys.append(key)
                data[key] = dict(
                    arm=arm,
                    workers=n,
                    elapsed_s=metric["parent_wall_s"],
                    bins=cpu_bins(read(directory / "run.activity.json"), metric),
                )
            panels.append((n, keys, None))
        subtitle = f"Windows {cfg} full default suite  /  matching physical cores and servers  /  five-second averages  /  time axis scaled per panel"
        draw(
            data,
            panels,
            dest / (cfg.lower() + "-utilization.png"),
            subtitle,
            ("Stock", "Prototype", "Port"),
            ("Stock C++", "Independent C++ prototype", "Ported stock C++"),
            matched_cores=True,
            panel_times=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "ports", "corrected", "dest"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    a = p.parse_args()
    run(a.root, a.ports, a.corrected, a.dest)
