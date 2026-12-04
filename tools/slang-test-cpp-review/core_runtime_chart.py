"""Plot stock and independent C++ wall times from the audited default-suite sweep."""

import argparse
import io
import json
import math
import zipfile
from pathlib import Path, PureWindowsPath

import pypdfium2 as pdfium
from reportlab.graphics import renderPDF
from reportlab.graphics.shapes import (
    Circle,
    Drawing,
    Group,
    Line,
    Polygon,
    Rect,
    String,
)
from reportlab.lib.colors import HexColor


CORES = (1, 2, 4, 8, 16)
SERIES = (("stock", "Stock", "#326498"), ("prototype", "Prototype", "#be572b"))


def load_pair(review, cfg, n, local_runs):
    file = review / f"{cfg.lower()}-{n}c-{n}s.json"
    sides = ("stock", "prototype")
    names = {side: f"{cfg.lower()}-default-{n}c-{n}s-{side}" for side in sides}
    protocols, runs = {}, {}
    archived = file.is_file()
    if archived:
        row = json.loads(file.read_bytes())
        if (row["cfg"], row["cores"]) != (cfg, n):
            raise ValueError(f"Incorrect sweep row in {file}")
        metrics = row["runs"]
        comparison = row["comparisons"]["stock-vs-prototype"]
        for side in sides:
            with zipfile.ZipFile(review / (names[side] + ".zip")) as evidence:
                protocols[side] = json.loads(evidence.read("protocol.json"))
                runs[side] = json.loads(evidence.read("run.json"))
    else:
        if local_runs is None:
            return None
        arms = {side: local_runs / name for side, name in names.items()}
        if not all((arm / "summary.json").is_file() for arm in arms.values()):
            return None
        from stock_port_review import compare

        comparison = compare(arms["stock"], arms["prototype"], io.StringIO())
        metrics = {}
        for side, arm in arms.items():
            protocols[side] = json.loads((arm / "protocol.json").read_bytes())
            runs[side] = json.loads((arm / "run.json").read_bytes())
            metrics[side] = json.loads((arm / "summary.json").read_bytes())

    for side in sides:
        protocol, run = protocols[side], runs[side]
        logical = set(protocol["logical"])
        physical = {
            (cpu["group"], cpu["core"])
            for cpu in protocol["topology"]
            if cpu["logical"] in logical
        }
        affinity = sum(1 << cpu for cpu in logical)
        command = run["command"]
        if (
            protocol["config"] != cfg.lower()
            or protocol["suite"] != "default"
            or protocol["mode"] != side
            or protocol["physical_cores"] != n
            or protocol["server_limit"] != n
            or len(logical) != n
            or len(physical) != n
            or int(protocol["mask"], 0) != affinity
            or int(run["job_affinity_mask"], 0) != affinity
            or int(run["coordinator_affinity_mask"], 0) != affinity
            or command != protocol["command"]
            or command[1:4] != ["-use-test-server", "-server-count", str(n)]
            or run["parent_wall_s"] != metrics[side]["wall_s"]
            or run["exit_code"] != metrics[side]["exit"]
        ):
            raise ValueError(f"Run or allocation mismatch in {names[side]}")
    for field in ("revision", "mask", "topology"):
        if protocols["stock"][field] != protocols["prototype"][field]:
            raise ValueError(f"Different {field} in {cfg} at {n} cores")
    return metrics, comparison, protocols["stock"]["revision"], archived


def upstream_eight_core_times(review):
    paths = [
        review.parent / "tot-device-order/pristine.zip",
        review.parent / "prototype-device-order/current-before.zip",
        review.parent / "prototype-device-order/current-after.zip",
    ]
    if not any(path.exists() for path in paths):
        return None

    times = []
    binaries = []
    for path in paths:
        with zipfile.ZipFile(path) as evidence:
            protocol = json.loads(evidence.read("protocol.json"))
            run = json.loads(evidence.read("run.json"))
        pristine = path.stem == "pristine"
        executable = PureWindowsPath(run["command"][0])
        if (
            executable.parent.parent.name != "Release"
            or executable.name
            != ("slang-test.exe" if pristine else "slang-test-cpp.exe")
            or protocol["variant"] != ("pristine" if pristine else "prototype")
            or protocol["revision"] != "f09b2bbfeff510b91e174abf012431b7acc32970"
            or protocol["ordered"]
            or run["command"] != protocol["command"]
            or run["command"][1:4] != ["-use-test-server", "-server-count", "8"]
            or protocol["mask"] != run["job_affinity_mask"]
            or protocol["mask"] != run["coordinator_affinity_mask"]
            or int(protocol["mask"], 0) != 0xC03C03
        ):
            raise ValueError(f"Unexpected upstream control in {path}")
        binaries.append(
            tuple(
                protocol["runtime_binaries"][k]
                for k in ("slang-compiler.dll", "test-server.exe")
            )
        )
        times.append(run["parent_wall_s"])
    if binaries[1] != binaries[2] or any(
        a == b for a, b in zip(binaries[0], binaries[1], strict=True)
    ):
        raise ValueError(
            "Upstream compiler and worker fingerprints differ from the documented comparison"
        )
    return times


def chart(review, output, local_runs=None):
    drawing = Drawing(1090, 545)
    drawing.add(Rect(0, 0, 1090, 545, fillColor=HexColor("#ffffff"), strokeColor=None))

    def label(x, y, value, size=11, color="#263746", bold=False, align="start"):
        drawing.add(
            String(
                x,
                y,
                str(value),
                fontSize=size,
                fillColor=HexColor(color),
                fontName="Helvetica-Bold" if bold else "Helvetica",
                textAnchor=align,
            )
        )

    def line(x1, y1, x2, y2, color, width=1, dash=None):
        drawing.add(
            Line(
                x1,
                y1,
                x2,
                y2,
                strokeColor=HexColor(color),
                strokeWidth=width,
                strokeDashArray=dash,
            )
        )

    def marker(x, y, side, color):
        if side == "stock":
            drawing.add(Circle(x, y, 4, fillColor=HexColor(color), strokeColor=None))
        else:
            drawing.add(
                Polygon(
                    [x, y + 5, x + 5, y, x, y - 5, x - 5, y],
                    fillColor=HexColor("#ffffff"),
                    strokeColor=HexColor(color),
                    strokeWidth=1.6,
                )
            )

    label(32, 500, "Full default-suite runtime by physical core count", 24, bold=True)
    for i, (side, name, color) in enumerate(SERIES):
        x = 33 + 150 * i
        line(x, 449, x + 25, 449, color, 2, [5, 3] if side == "prototype" else None)
        marker(x + 12, 449, side, color)
        label(
            x + 32,
            445,
            "Independent C++ prototype" if side == "prototype" else "Stock slang-test",
            12,
        )

    revisions = {}
    awaiting_archive = []
    for panel, cfg in enumerate(("Release", "Debug")):
        offset = 535 * panel
        rows = {}
        differences = set()
        for n in CORES:
            pair = load_pair(review, cfg, n, local_runs)
            if pair is None:
                continue
            rows[n], comparison, revision, archived = pair
            if revisions.setdefault(cfg, revision) != revision:
                raise ValueError(f"Multiple {cfg} revisions in the sweep")
            if not archived:
                awaiting_archive.append(f"{cfg} {n}-core")
            if (
                comparison["case_differences"]
                or comparison["different_products"]
                or rows[n]["stock"]["exit"] != rows[n]["prototype"]["exit"]
                or comparison["matched_sessions"] != comparison["stock_sessions"]
                or comparison["matched_sessions"] != comparison["port_sessions"]
            ):
                differences.add(n)
        if not rows:
            raise ValueError(f"No audited {cfg} runs in {review}")
        maximum = max(
            r[side]["wall_s"] / 60 for r in rows.values() for side, _, _ in SERIES
        )
        step = next(
            s
            for s in (1, 2, 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240)
            if maximum <= 6 * s
        )
        limit = step * math.ceil(maximum / step)
        left, right, bottom, height = offset + 100, offset + 502, 172, 201
        label(offset + 32, 405, cfg, 18, bold=True)
        label(
            offset + 32,
            385,
            f"Elapsed minutes  /  stock baseline {revisions[cfg][:9]}",
            10,
        )
        for tick in range(0, limit + 1, step):
            y = bottom + height * tick / limit
            line(left, y, right, y, "#dce3e9")
            label(left - 9, y - 3, tick, 10, align="end")
        for i, n in enumerate(CORES):
            x = left + (right - left) * i / 4
            label(
                x,
                bottom - 17,
                f"{n}*" if n in differences else n,
                11,
                bold=True,
                align="middle",
            )
        label(
            (left + right) / 2,
            bottom - 37,
            "Physical cores (doubling scale)",
            10,
            align="middle",
        )
        for j, (side, name, color) in enumerate(SERIES):
            previous = None
            label(offset + 14, 105 - 18 * j, name, 10, color, bold=True)
            for i, n in enumerate(CORES):
                x = left + (right - left) * i / 4
                if n not in rows:
                    label(x, 105 - 18 * j, "—", 10, align="middle")
                    previous = None
                    continue
                seconds = rows[n][side]["wall_s"]
                y = bottom + height * seconds / (60 * limit)
                if previous is not None:
                    line(
                        *previous,
                        x,
                        y,
                        color,
                        2,
                        [5, 3] if side == "prototype" else None,
                    )
                marker(x, y, side, color)
                previous = (x, y)
                minutes, remainder = divmod(round(seconds), 60)
                label(
                    x,
                    105 - 18 * j,
                    f"{minutes}:{remainder:02d}",
                    10,
                    color,
                    align="middle",
                )

    baseline_note = "Stock revisions shown in each panel"
    if revisions == {
        "Release": "783706505ad5635cde24d2f59e6f393bc52d4e95",
        "Debug": "d1e043f56df51cbc5b8d574eaf590c74e8326f26",
    }:
        baseline_note = "Stock revisions predate upstream PR #14847"
    label(
        32,
        476,
        f"Windows   /   One server per physical core   /   One run per point   /   {baseline_note}",
        12,
    )
    label(
        32,
        54,
        (
            "Tables use minutes:seconds. A dash marks a pending pair. Each panel has its own time scale. "
            + "Retained-file audit pending for "
            + ", ".join(awaiting_archive)
            + "."
            if awaiting_archive
            else "Table values are minutes:seconds. A dash indicates a pending comparison. Each panel uses its own linear time scale."
        ),
        10,
    )
    label(
        32,
        36,
        "* The two runs differ in case histories, exit status, audited executables or normalized replay recordings.",
        10,
    )
    label(
        32,
        18,
        "The 16-core allocation uses eight performance and eight efficiency cores. Timings include native failures and retries.",
        10,
    )
    upstream = upstream_eight_core_times(review)
    if upstream is not None:
        curves = Group(*drawing.contents)
        curves.translate(0, 77)
        drawing = Drawing(1090, 622)
        drawing.add(
            Rect(0, 0, 1090, 622, fillColor=HexColor("#ffffff"), strokeColor=None)
        )
        drawing.add(curves)
        line(32, 76, 1058, 76, "#dce3e9")
        label(
            32,
            56,
            "December 3 upstream snapshot  /  separate Release trial at 8 cores and 8 servers",
            12,
            bold=True,
        )
        label(32, 35, f"Pristine stock   {upstream[0]:.2f} s", 13, "#326498", bold=True)
        label(
            260,
            35,
            f"Independent prototype   {upstream[1]:.2f} s and {upstream[2]:.2f} s",
            13,
            "#be572b",
            bold=True,
        )
        label(
            32,
            15,
            "Fixture f09b2bbfe. Compiler and worker binaries differed between runners. The upstream trial measured Release at this core count only.",
            10,
        )
    pdf = pdfium.PdfDocument(renderPDF.drawToString(drawing))
    try:
        page = pdf[0]
        bitmap = page.render(scale=1.6)
        bitmap.to_pil().save(output)
        bitmap.close()
        page.close()
    finally:
        pdf.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--local-runs",
        type=Path,
        help="Include completed stock/prototype pairs from an arms directory while their fixture archive is pending",
    )
    args = parser.parse_args()
    chart(args.review, args.output, args.local_runs)
