"""Render the follow-up comparison from completed, equal-worker Windows experiment blocks."""
import argparse
from bisect import bisect_left
import json
import math
from pathlib import Path

from activity_report import summarize
from shared_outputs import audit as shared_outputs
from startup_trial import FOUR_WORKER_ORDERS, ORDERS, read


NAMES = {"cpp":"Stock C++", "serial":"Rust, serial discovery", "readers":"Rust, parallel discovery",
         "mixed":"Rust, parallel discovery and file reordering"}
SUITES = {"docs":"Generated documentation tests and units", "default":"Default tests and units"}


def verdicts(folder, mode):
    with (folder/f"parity-{mode}.jsonl").open(encoding="utf-8") as events:
        return {r["case"]:(r["rust_attempts"][:1], r["rust"]) for r in map(json.loads,events)}


def pre_neural_completions(folder, mode):
    offsets=read(folder/(mode+".offsets.json"))
    sizes=[size for size,_ in offsets]
    position=0
    done=[]
    cases=set()
    with (folder/(mode+"-events.jsonl")).open("rb") as stream:
        for line in stream:
            position+=len(line)
            row=json.loads(line)
            if row["event"]=="manifest":
                path=row["file"]
                if path.startswith("tests/") and path<"tests/neural/":
                    cases.add(row["case"])
            elif row["event"]=="attempt" and row["attempt"]==1 and row["case"] in cases:
                cases.remove(row["case"])
                done.append(offsets[bisect_left(sizes,position)][1])
    if cases or not done:
        raise ValueError(f"{folder}/{mode} is missing {len(cases)} pre-neural first attempts")
    return len(done),done[math.ceil(0.9*len(done))-1],done[-1]


def draw(root, target, limits):
    from reportlab.graphics import renderPDF
    from reportlab.graphics.charts.lineplots import LinePlot
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib.colors import HexColor
    import pypdfium2 as pdfium

    width=26+487*len(limits)
    fig = Drawing(width,660)
    fig.add(Rect(0,0,width,660,fillColor=HexColor("#ffffff"),strokeColor=None))
    def label(x,y,s,size=11,bold=False):
        fig.add(String(x,y,s,fontName="Helvetica-Bold" if bold else "Helvetica",fontSize=size,fillColor=HexColor("#253a50")))
    label(45,625,"CPU utilization across the full Windows runs",22,True)
    label(45,603,"Process-tree CPU seconds per second  /  five-second averages  /  normal retries")
    styles = {"cpp":"#266292","serial":"#ae582b","readers":"#198970","mixed":"#78529e"}
    for (mode,color),x in zip(styles.items(),[45,182,390,623]):
        fig.add(Line(x,574,x+18,574,strokeColor=HexColor(color),strokeWidth=2))
        label(x+23,571,NAMES[mode],10)
    for suite, y in (("docs",357),("default",86)):
        series={}
        for workers in limits:
            folder=root/f"{suite}-{workers}"
            series[workers]=[]
            for mode in styles:
                bins=summarize(read(folder/(mode+".activity.json")),read(folder/(mode+".json")))["bins"]
                series[workers].append([(b["t"],b["cores"]) for b in bins])
        step=20 if suite=="docs" else 60
        xmax=step*math.ceil(max(v[-1][0] for group in series.values() for v in group)/step)
        for column,workers in enumerate(limits):
            x=48+487*column
            label(x,y+163,f"{SUITES[suite]}   /   {workers} workers",14,True)
            chart=LinePlot()
            chart.x,chart.y,chart.width,chart.height=x,y,408,140
            chart.data=series[workers]
            chart.xValueAxis.valueMin,chart.xValueAxis.valueMax,chart.xValueAxis.valueStep=0,xmax,step
            chart.yValueAxis.valueMin,chart.yValueAxis.valueMax,chart.yValueAxis.valueStep=0,24,4
            for axis in (chart.xValueAxis,chart.yValueAxis):
                axis.labels.fontSize=9
                axis.strokeColor=HexColor("#92a3ae")
            chart.yValueAxis.visibleGrid=True
            chart.yValueAxis.gridStrokeColor=HexColor("#dde4ea")
            for i,color in enumerate(styles.values()):
                chart.lines[i].strokeColor=HexColor(color)
                chart.lines[i].strokeWidth=1.6
            fig.add(chart)
            label(x+110,y-32,"Seconds since coordinator launch",10)
    with pdfium.PdfDocument(renderPDF.drawToString(fig)) as pdf:
        page=pdf[0]
        bitmap=page.render(scale=1.6)
        bitmap.to_pil().save(target)
        bitmap.close()
        page.close()


def report(root, dest):
    orders=list(ORDERS)
    if all((root/f"{suite}-4/results.json").is_file() for suite in SUITES):
        orders.extend(FOUR_WORKER_ORDERS)
    rows_by_block = {(s,w):read(root/f"{s}-{w}/results.json") for s,w,_ in orders}
    limits=sorted({w for _,w in rows_by_block})
    lines=["# Parallel discovery and file-order trial","",
        "Each row uses the same pinned fixture revision, native Release tools, worker limit and normal retry policy. Each arm ran once in its own fixture. Wall time ends at coordinator exit. Peak memory covers the Windows Job Object. The host had 24 logical CPUs and an RTX 4090.","",
        "| Suite | Workers | Runner | Elapsed (s) | Rust vs. C++ (s) | Half the workers active (s) | First Rust dispatch (s) | Peak (GiB) |",
        "|---|---:|---|---:|---:|---:|---:|---:|"]
    diffs=[]
    for (suite,workers), rows in sorted(rows_by_block.items()):
        folder=root/f"{suite}-{workers}"
        baseline=verdicts(folder,"serial")
        for mode, name in NAMES.items():
            r=rows[mode]
            delta=f"{r['seconds']-rows['cpp']['seconds']:+.2f}" if mode!="cpp" else "—"
            dispatch=f"{r['dispatch_s']:.2f}" if mode!="cpp" else "—"
            lines.append(f"| {SUITES[suite]} | {workers} | {name} | {r['seconds']:.2f} | {delta} | {r['half_pool_s']:.2f} | {dispatch} | {r['peak_gib']:.2f} |")
            if mode!="cpp":
                observed=verdicts(folder,mode)
                differences={case:[baseline.get(case),observed.get(case)] for case in sorted(baseline.keys()|observed.keys()) if baseline.get(case)!=observed.get(case)}
                (folder/(mode+"-vs-serial.json")).write_text(json.dumps(differences,indent=2),encoding="utf-8")
                changed_finals=sum(a is None or b is None or a[1]!=b[1] for a,b in differences.values())
                diffs.append(f"| {SUITES[suite]} | {workers} | {name} | {r['native_ids']:,} | {r['rust_ids']:,} | {r['issues'].get('first-verdict',0)} | {r['issues'].get('final-verdict',0)} | {len(differences)} | {changed_finals} |")
    lines+=["","The worker milestone is the first roughly 250 ms sample with at least half the native worker groups receiving CPU. Rust dispatch times are approximate. They mark when the external supervisor's caller first saw the buffered dispatch record in the file, polled every 100 ms.","",
        "![Whole-process-tree CPU utilization in absolute seconds at matched worker limits](startup-utilization.png)","",
        "## Where startup time went","",
        "The serial and parallel discovery arms use the same file order. Each Rust coordinator measured its own setup phases before starting test execution. Other setup includes the path walk, unit registration and manifest preparation. A positive saving means the parallel-reader arm finished that milestone sooner.","",
        "| Suite | Workers | Reader threads | Read, parse and select, serial → parallel (s) | Backend and API probes, serial → parallel (s) | Other setup, serial → parallel (s) | First dispatch saving (s) | Whole-run saving (s) |",
        "|---|---:|---:|---|---|---|---:|---:|"]
    for (suite, workers), rows in sorted(rows_by_block.items()):
        stages = []
        for mode in ("serial", "readers"):
            phases = rows[mode]["startup"]["seconds"]
            discovery = phases["read_parse_and_select_files"]
            probes = phases["load_checker_and_probe_backends"] + phases["probe_render_apis"]
            stages.append((discovery, probes, sum(phases.values()) - discovery - probes))
        stage_cells = " | ".join(f"{serial:.2f} → {parallel:.2f}" for serial, parallel in zip(*stages))
        readers = rows["readers"]["startup"]["discovery_readers"]
        dispatch_saved = rows["serial"]["dispatch_s"] - rows["readers"]["dispatch_s"]
        elapsed_saved = rows["serial"]["seconds"] - rows["readers"]["seconds"]
        lines.append(f"| {SUITES[suite]} | {workers} | {readers} | {stage_cells} | {dispatch_saved:+.2f} | {elapsed_saved:+.2f} |")
    lines+=["",
        "## Time before neural tests","",
        "The history order preserves the two sets of files before and from the neural directory. The window runs from the first file dispatch to the first dispatch from the second set. An outstanding request includes time waiting on native tools or hardware.","",
        "| Workers | Rust configuration | Discovery read and parse (s) | Window (s) | Mean CPU cores | Mean outstanding requests |","|---:|---|---:|---:|---:|---:|"]
    for workers in limits:
        for mode in ("serial","readers","mixed"):
            r=rows_by_block["default",workers][mode]
            lines.append(f"| {workers} | {NAMES[mode]} | {r['startup']['seconds']['read_parse_and_select_files']:.2f} | {r['pre_neural_s']:.2f} | {r['pre_neural_mean_cores']:.2f} | {r['pre_neural_outstanding']:.2f} |")
    lines+=["","A worker can still be processing an earlier file when another worker reaches the neural directory. The completion measurements below follow every selected pre-neural case until its first disposition, including ignored cases. Times start at first dispatch and include native execution and result checking.","",
        "| Workers | Rust configuration | Pre-neural case IDs | 90% complete (s) | All complete (s) |","|---:|---|---:|---:|---:|"]
    for workers in limits:
        for mode in ("serial","readers","mixed"):
            total,p90,last=pre_neural_completions(root/f"default-{workers}",mode)
            start=rows_by_block["default",workers][mode]["dispatch_s"]
            lines.append(f"| {workers} | {NAMES[mode]} | {total:,} | {p90-start:.2f} | {last-start:.2f} |")
    lines+=["","## Concurrent compiler outputs","",
        "Each row counts explicit slangc `-o` paths named by different source files on Windows. The overlap count uses dispatch and reply records from separate workers. It identifies requests in flight together. Filesystem writes and implicit module inputs are outside this measurement.","",
        "| Default suite workers | Rust configuration | Shared paths | Overlapping request pairs per path |",
        "|---:|---|---:|---|"]
    for workers in limits:
        folder=root/f"default-{workers}"
        for mode in ("serial","readers","mixed"):
            result=shared_outputs(folder/(mode+"-events.jsonl"))
            (folder/(mode+"-shared-outputs.json")).write_text(json.dumps(result,indent=2),encoding="utf-8")
            lines.append(f"| {workers} | {NAMES[mode]} | {len(result['shared_paths'])} | {len(result['overlaps'])} |")
    lines+=["","## Correctness","","The serial and parallel Rust arms emitted identical ordered manifests within each worker and suite combination. Each verdict column counts case IDs. The native reference and candidate may also differ in which IDs they emit.","",
        "| Suite | Workers | Runner | Native IDs | Rust IDs | First verdict differences vs. C++ | Final verdict differences vs. C++ | Any first or final difference vs. serial Rust | Final differences vs. serial Rust |","|---|---:|---|---:|---:|---:|---:|---:|---:|",*diffs,"",
        "[Initial measurements and trial decision](comparison.md) · [Runner design](design.md)"]
    draw(root,dest/"startup-utilization.png",limits)
    (dest/"startup.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment",type=Path)
    parser.add_argument("review_directory",type=Path)
    args=parser.parse_args()
    report(args.experiment,args.review_directory)
