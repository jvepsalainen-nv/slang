"""Align CPU, sampled NVIDIA engine activity and native requests for the published generated R1 chart."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from profile_run import cpu_bins
from trace_analysis import inspect_window, trace_rows


def read(path):
    return json.loads(path.read_bytes())


def describe(arm, window):
    run = read(arm / "run.json")
    protocol = read(arm/"protocol.json")
    slots = int(arm.name.split("-")[1])
    if (protocol["physical_cores"] != 8 or protocol["worker_ceiling"] != slots or
            protocol["gpu_ceiling"] != slots or run["job_affinity_mask"] != protocol["mask"] or
            run["remaining_after_cleanup"]):
        raise ValueError(f"Unmatched limits or incomplete cleanup in {arm}")
    result = dict(arm=arm.name, wall_s=run["parent_wall_s"],
                  cpu=cpu_bins(read(arm / "run.activity.json"), run), gpu=[])
    for row in read(arm / "run.workers.json"):
        for device in (row.get("nvidia") or [])[:1]:
            if isinstance(device, dict) and isinstance(device.get("gpu_busy_percent"), (int, float)):
                result["gpu"].append([row["t_s"], device["gpu_busy_percent"]])
    if not (arm / "events.jsonl").exists():
        return result
    events = trace_rows(arm / "events.jsonl")
    active = set()
    durations = defaultdict(float)
    last = 0
    for event in events:
        t = (event["run"] - run["launch_utc_ns"]) / 1e9 + event["us"] / 1e6
        while last < t:
            bucket = int(last // 5)
            stop = min(t, (bucket + 1) * 5)
            durations[bucket] += len(active) * (stop - last)
            last = stop
        if event["event"] == "dispatch":
            active.add(event["request"])
        elif event["event"] in ("ack", "worker_fault", "output_error"):
            active.discard(event["request"])
    result["rpc"] = [[i*5 + min(5, result["wall_s"]-i*5)/2,
                      value/min(5, result["wall_s"]-i*5)] for i,value in sorted(durations.items())
                     if i*5 < result["wall_s"]]
    detail = inspect_window(arm, *window)
    result["window"] = {key: detail[key] for key in ("start_s", "end_s", "event_counts", "queue_depth_seconds",
                                                       "total_native_slot_s", "total_group_slot_s")}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paired", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    from reportlab.graphics import renderPDF
    from reportlab.graphics.charts.lineplots import LinePlot
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib.colors import HexColor
    import pypdfium2 as pdfium
    drawing = Drawing(1210, 666)
    rows = []
    def label(x, y, value, size=11, color="#18364a", bold=False):
        drawing.add(String(x,y,value,fontName="Helvetica-Bold" if bold else "Helvetica",
                           fontSize=size,fillColor=HexColor(color)))
    label(42,630,"Generated suite on eight performance cores",20,bold=True)
    label(42,606,"First published pair at each cap. Shading marks the file interval inspected in the event stream.")
    for col, (slots, interval) in enumerate(((4, (50,65)), (8, (35,50)), (16, (30,45)))):
        x = 52 + col*397
        label(x,568,f"{slots} server slots",16,bold=True)
        arms = [describe(args.paired/f"generated-{slots}-r1-{name}",interval) for name in ("stock","prototype")]
        rows.extend(arms)
        colors = ["#2468ae","#c65b15"]
        for i,arm in enumerate(arms):
            label(x+i*112,547,f"{['Stock','Prototype'][i]}  {arm['wall_s']:.1f} s",10,colors[i],True)
        charts = [("Tree CPU (core-equivalents)", 8, 2, [[(b["t"],b["cores"]) for b in a["cpu"]] for a in arms]),
                  ("GPU busy (% of device sample)", 100, 25, [a["gpu"] for a in arms]),
                  ("Native requests in flight (prototype)", 16, 4, [arms[1]["rpc"]])]
        for i,(title,maximum,step,curves) in enumerate(charts):
            bottom = 405-i*157
            label(x,bottom+116,title,11,bold=True)
            width,height = 325,104
            drawing.add(Rect(x+interval[0]*width/150,bottom,(interval[1]-interval[0])*width/150,height,
                             fillColor=HexColor("#EDF1F3"),strokeWidth=0,strokeColor=None))
            chart = LinePlot()
            chart.x,chart.y,chart.width,chart.height = x,bottom,width,height
            chart.data = curves
            chart.xValueAxis.valueMin,chart.xValueAxis.valueMax,chart.xValueAxis.valueStep = 0,150,30
            chart.yValueAxis.valueMin,chart.yValueAxis.valueMax,chart.yValueAxis.valueStep = 0,maximum,step
            chart.yValueAxis.visibleGrid=True
            chart.yValueAxis.gridStrokeColor=HexColor("#D7DDE2")
            chart.yValueAxis.gridStrokeWidth=.5
            for axis in (chart.xValueAxis,chart.yValueAxis):
                axis.labels.fontSize=8
            for j in range(len(curves)):
                chart.lines[j].strokeColor=HexColor(colors[1 if i==2 else j])
                chart.lines[j].strokeWidth=1.5
            drawing.add(chart)
        label(x+70,54,"Seconds from runner launch",10)
    label(42,22,"CPU and requests use five-second means. GPU samples cover the whole RTX 4090, approximately every two seconds. Stock has no coordinator request trace.",10)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out/"chart-data.json").write_text(json.dumps(rows, indent=2)+"\n")
    with pdfium.PdfDocument(renderPDF.drawToString(drawing)) as doc:
        page=doc[0]
        bitmap=page.render(scale=1.5)
        bitmap.to_pil().save(args.out/"generated-cpu-gpu.png")
        bitmap.close()
        page.close()


if __name__ == "__main__":
    main()
