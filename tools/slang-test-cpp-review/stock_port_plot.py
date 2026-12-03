"""Draw the stock-port timelines with the same sampler, binning, rows and scales as the prototype review."""

import argparse
from pathlib import Path

from plot import draw
from profile_run import cpu_bins, read


def plot_ports(root, corrected, dest, suite, cfg, modes):
    slots = 4 if suite == "cpu" else 8
    stock = (
        corrected / "arms" / f"{cfg}-nogpu-4c-4s-stock" / "primary"
        if suite == "cpu"
        else root / "arms" / f"{cfg}-{suite}-stock-r1"
    )
    names = {
        "buffer": "Adaptive buffer",
        "blocking": "Blocking input",
        "scheduled": "History scheduler",
    }
    panels, data = [], {}
    for mode in modes:
        keys = []
        for arm, directory in (("A", stock), ("B", root / "arms" / f"{cfg}-{suite}-{mode}-r1")):
            key = arm + mode
            run, protocol = read(directory / "run.json"), read(directory / "protocol.json")
            if (
                protocol["server_limit"] != slots
                or protocol["physical_cores"] != slots
                or run["job_affinity_mask"] != protocol["mask"]
                or run["remaining_after_cleanup"]
            ):
                raise ValueError(f"Invalid allocation or cleanup at {directory}")
            data[key] = dict(
                arm=arm,
                workers=slots,
                elapsed_s=run["parent_wall_s"],
                bins=cpu_bins(read(directory / "run.activity.json"), run),
            )
            keys.append(key)
        panels.append((slots, keys, names[mode]))
    subtitle = f"Windows {cfg.capitalize()} {suite} selection  /  {slots} physical cores and {slots} servers  /  five-second averages  /  repetition 1"
    draw(
        data,
        panels,
        dest / (f"{cfg}-{suite}-utilization.png"),
        subtitle,
        ("Stock", "Port"),
        ("Frozen stock C++", "Patched stock C++"),
        ci_cpu=suite == "cpu",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "corrected", "dest"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    for suite, cfg, modes in (
        ("generated", "release", ("buffer", "blocking", "scheduled")),
        ("default", "release", ("blocking", "scheduled")),
        ("cpu", "release", ("buffer", "blocking", "scheduled")),
        ("cpu", "debug", ("blocking", "scheduled")),
    ):
        plot_ports(a.root, a.corrected, a.dest, suite, cfg, modes)
