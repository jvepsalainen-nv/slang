"""Plot stock and independent C++ wall times from the audited default-suite sweep."""

import argparse
import json
import math
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
from reportlab.graphics import renderPDF
from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect, String
from reportlab.lib.colors import HexColor


CORES = (1, 2, 4, 8, 16)
SERIES = (("stock", "Stock", "#326498"), ("prototype", "Prototype", "#be572b"))


def chart(review, output):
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
    for panel, cfg in enumerate(("Release", "Debug")):
        offset = 535 * panel
        rows = {}
        differences = set()
        for n in CORES:
            file = review / f"{cfg.lower()}-{n}c-{n}s.json"
            if file.is_file():
                row = json.loads(file.read_bytes())
                if (row["cfg"], row["cores"]) != (cfg, n):
                    raise ValueError(f"Incorrect sweep row in {file}")
                for side, _, _ in SERIES:
                    archive = review / f"{cfg.lower()}-default-{n}c-{n}s-{side}.zip"
                    with zipfile.ZipFile(archive) as evidence:
                        protocol = json.loads(evidence.read("protocol.json"))
                        run = json.loads(evidence.read("run.json"))
                    if (
                        protocol["config"] != cfg.lower()
                        or protocol["suite"] != "default"
                        or protocol["mode"] != side
                        or protocol["physical_cores"] != n
                        or protocol["server_limit"] != n
                        or run["parent_wall_s"] != row["runs"][side]["wall_s"]
                    ):
                        raise ValueError(f"Run or allocation mismatch in {archive}")
                    revision = protocol["revision"]
                    if revisions.setdefault(cfg, revision) != revision:
                        raise ValueError(f"Multiple {cfg} revisions in the sweep")
                rows[n] = row["runs"]
                comparison = row["comparisons"]["stock-vs-prototype"]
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
        "Table values are minutes:seconds. A dash indicates a pending comparison. Each panel uses its own linear time scale.",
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
    args = parser.parse_args()
    chart(args.review, args.output)
