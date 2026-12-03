"""Plot stock and prototype C++ utilization with ReportLab's LinePlot and PDFium rasterization."""
import math
from pathlib import Path
from reportlab.graphics import renderPDF
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor
import pypdfium2 as pdfium


def plot(root, suite, output, reference="stock", slots_to_plot=(4, 8, 16), matched_cores=False,
         shared_eight=None):
    from profile_run import read, cpu_bins
    data = {}
    ci_cpu = suite in ("ci-debug", "ci-release")
    for slots in slots_to_plot:
        for arm, name in (("A", reference), ("B", "prototype")):
            arm_root = shared_eight if slots == 8 and shared_eight else root
            directory = (arm_root / f"{suite.removeprefix('ci-')}-nogpu-4c-{slots}s-{name}" / "primary"
                         if ci_cpu else arm_root / f"{suite}-{slots}-r1-{name}")
            protocol = read(directory / "protocol.json")
            metric = read(directory / "run.json")
            allocated = 4 if ci_cpu else slots if matched_cores else 8
            if (protocol["server_limit" if ci_cpu else "worker_ceiling"] != slots or protocol["physical_cores"] != allocated
                    or len(protocol["logical" if ci_cpu else "selected_logical"]) != allocated):
                raise ValueError(f"Unmatched caps in {directory}")
            if metric["job_affinity_mask"] != protocol["mask"] or metric["remaining_after_cleanup"]:
                raise ValueError(f"Unverified affinity or tree cleanup in {directory}")
            data[arm+str(slots)] = dict(workers=slots, arm=arm, elapsed_s=metric["parent_wall_s"],
                bins=cpu_bins(read(directory / "run.activity.json"), metric))
    limits=sorted({r["workers"] for r in data.values()})
    allocation = "one physical core per server" if matched_cores else "eight physical cores"
    subtitle = (f"Windows {suite.removeprefix('ci-').capitalize()} CI CPU selection  /  four physical cores  /  five-second averages  /  one local pair per cap"
                if ci_cpu else f"{suite.capitalize()} Windows suite and native units  /  {allocation}  /  normal retries  /  five-second averages  /  paired repetition 1")
    names = ("Stock", "Prototype") if reference == "stock" else ("Serial reads", "Parallel reads")
    legends = ("Stock C++", "C++ prototype") if reference == "stock" else (
        "C++ prototype, serial reads", "C++ prototype, parallel reads")
    panels = [(limit, sorted(k for k,r in data.items() if r["workers"]==limit), None) for limit in limits]
    draw(data, panels, output, subtitle, names, legends, ci_cpu=ci_cpu, matched_cores=matched_cores)


def draw(data, panels, output, subtitle, arm_names, legends, *, ci_cpu=False, matched_cores=False, panel_times=False):
    width,height=10+500*len(panels),735
    drawing=Drawing(width,height)
    drawing.add(Rect(0,0,width,height,fillColor=HexColor("#ffffff"),strokeColor=None))
    def label(x,y,s,size=10,bold=False,color="#223247"):
        drawing.add(String(x,y,s,fontName="Helvetica-Bold" if bold else "Helvetica",fontSize=size,fillColor=HexColor(color)))
    label(45,698,"CPU utilization during the Slang test suite",25,True)
    label(45,675,subtitle,12)
    colors={"A":"#326498","B":"#be572b","C":"#268064"}
    arm_keys = sorted({r["arm"] for r in data.values()})
    names = dict(zip(arm_keys, arm_names, strict=True))
    for i,(arm,s) in enumerate(zip(arm_keys, legends, strict=True)):
        x=45+i*190;drawing.add(Line(x,648,x+24,648,strokeColor=HexColor(colors[arm]),strokeWidth=2.4))
        label(x+30,644,s.replace("’","'"),11)
    rows=[("cores","CPU core-equivalents used",4 if ci_cpu else 8),
          ("worker_running","Native worker groups on CPU",None),
          ("worker_cpu_active_interval","Native worker groups receiving CPU in each interval",None)]
    longest=max(data[key]["elapsed_s"] for _,keys,_ in panels for key in keys)
    step=10**math.floor(math.log10(longest/7))
    xtick=min((n*step for n in (1,2,5,10)),key=lambda tick:abs(longest/tick-7))
    xmax=xtick*math.ceil(longest/xtick)
    if ci_cpu:
        # Both server caps share the same four-core allocation. Keep the CPU axes
        # identical and retain tiny excursions from Windows accounting granularity.
        ci_core_max = max(4.0, max(b["cores"] for run in data.values() for b in run["bins"]))
    for column,(limit,keys,custom_title) in enumerate(panels):
        if not keys:continue
        if panel_times:
            longest = max(data[k]["elapsed_s"] for k in keys)
            step = 10**math.floor(math.log10(longest/7))
            xtick = min((n*step for n in (1,2,5,10)),key=lambda tick:abs(longest/tick-7))
            xmax = xtick*math.ceil(longest/xtick)
        x=57+column*500
        title = f"{limit} worker slot" + ("s" if limit != 1 else "")
        if matched_cores:
            title += f"  /  {limit} physical core" + ("s" if limit != 1 else "")
            if limit == 16:
                title += " (8 P + 8 E)"
        label(x,611,custom_title or title,17,True)
        for index,key in enumerate(keys):
            arm=data[key]["arm"]
            name=names[arm]
            label(x+index*130,594,f"{name}  {data[key]['elapsed_s']:,.1f} s",10,True,colors[arm])
        for i,(field,title,fixed) in enumerate(rows):
            bottom=452-i*188
            label(x,bottom+129,title,11,True)
            vals=[[(b["t"],b[field]) for b in data[k]["bins"]] for k in keys]
            maxval=max(y for series in vals for _,y in series)
            if matched_cores and field == "cores":
                fixed = limit
            ystep = 2
            if not fixed or matched_cores:
                if limit <= 2:
                    ystep = 1
                elif limit == 16:
                    ystep = 4
            ymax=max(fixed or limit,ystep*math.ceil(maxval/ystep))
            if ci_cpu and field == "cores":
                ymax=ci_core_max
            elif matched_cores and field == "cores":
                ymax=max(limit,maxval)
            chart=LinePlot();chart.x=x;chart.y=bottom;chart.width=406;chart.height=110;chart.data=vals
            chart.xValueAxis.valueMin=0;chart.xValueAxis.valueMax=xmax;chart.xValueAxis.valueStep=xtick
            chart.yValueAxis.valueMin=0;chart.yValueAxis.valueMax=ymax;chart.yValueAxis.valueStep=ystep
            for axis in (chart.xValueAxis,chart.yValueAxis):
                axis.strokeColor=HexColor("#9ba8b5");axis.strokeWidth=.5
                axis.labels.fillColor=HexColor("#3a4855");axis.labels.fontSize=8
            chart.yValueAxis.visibleGrid=True;chart.yValueAxis.gridStrokeColor=HexColor("#dce3e9");chart.yValueAxis.gridStrokeWidth=.55
            for j,key in enumerate(keys):
                chart.lines[j].strokeColor=HexColor(colors[data[key]["arm"]]);chart.lines[j].strokeWidth=1.6
            drawing.add(chart)
        label(x+97,50,"Seconds since runner launch",10)
    label(45,18,"CPU covers the whole process tree. A worker group is a test-server and its children. Every 250 ms we count groups running at the sample and groups receiving at least 1 ms of CPU since the last sample.",10)
    pdf=pdfium.PdfDocument(renderPDF.drawToString(drawing))
    try:
        page=pdf[0];bitmap=page.render(scale=1.6)
        bitmap.to_pil().save(output)
        bitmap.close();page.close()
    finally:pdf.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("suite", choices=["default","generated","ci-debug","ci-release"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", choices=["stock", "serial"], default="stock")
    parser.add_argument("--slots",type=int,nargs="+",choices=(1,2,4,8,16),default=(4,8,16))
    parser.add_argument("--matched-cores", action="store_true")
    parser.add_argument("--shared-eight", type=Path, help="Reuse the fixed matrix's measured eight-core pair")
    a = parser.parse_args()
    plot(a.root, a.suite, a.output, a.reference, a.slots, a.matched_cores, a.shared_eight)
