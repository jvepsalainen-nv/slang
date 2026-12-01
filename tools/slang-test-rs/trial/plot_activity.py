"""Make the C++ and Rust runtime chart with ReportLab's LinePlot and PDFium rasterization."""
import argparse
import json
import math
from pathlib import Path
from reportlab.graphics import renderPDF
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor
import pypdfium2 as pdfium


def plot(root, generated=False, output=None):
    if generated:
        from activity_report import load, summarize
        data={}
        for slots in (4,8,16):
            folder=root/("repeat-windows-docs-1" if slots==4 else "matched-docs")
            for arm in "AB":
                key=arm if slots==4 else f"1-{arm}{slots}"
                raw=load(folder/(key+".activity.json"))
                metric=load(folder/(key+".json"))
                assert metric["command"][metric["command"].index("-server-count")+1]==str(slots)
                data[arm+str(slots)]=dict(summarize(raw,metric),arm=arm,workers=slots)
        suite="Generated documentation suite and native units  /  normal retries"
        default_output=root/"generated-core-utilization.png"
    else:
        data=json.loads((root/"runtime-activity.json").read_text())
        suite="Full Windows default suite  /  retries disabled"
        default_output=root/"cpp-rust-runtime.png"
    limits=sorted({r["workers"] for r in data.values() if r["arm"] in ("A","B")})
    width,height=10+500*len(limits),735
    drawing=Drawing(width,height)
    drawing.add(Rect(0,0,width,height,fillColor=HexColor("#ffffff"),strokeColor=None))
    def label(x,y,s,size=10,bold=False,color="#223247"):
        drawing.add(String(x,y,s,fontName="Helvetica-Bold" if bold else "Helvetica",fontSize=size,fillColor=HexColor(color)))
    label(45,698,"CPU utilization before the Rust startup change",25,True)
    label(45,675,suite+"  /  24 logical CPUs available to each run  /  five-second averages",12)
    colors={"A":"#326498","B":"#be572b"}
    for i,(arm,s) in enumerate((("A","Stock C++"),("B","Rust with serial discovery"))):
        x=45+i*190;drawing.add(Line(x,648,x+24,648,strokeColor=HexColor(colors[arm]),strokeWidth=2.4))
        label(x+30,644,s.replace("’","'"),11)
    rows=[("cores","CPU core-equivalents used",24),
          ("worker_running","Native worker groups on CPU",None),
          ("worker_cpu_active_interval","Native worker groups receiving CPU in each interval",None)]
    panels=[(limit,sorted(key for key,r in data.items() if r["workers"]==limit and r["arm"] in colors))
            for limit in limits]
    longest=max(data[key]["elapsed_s"] for _,keys in panels for key in keys)
    step=10**math.floor(math.log10(longest/7))
    xtick=min((n*step for n in (1,2,5,10)),key=lambda tick:abs(longest/tick-7))
    xmax=xtick*math.ceil(longest/xtick)
    for column,(limit,keys) in enumerate(panels):
        if not keys:continue
        x=57+column*500
        label(x,611,f"{limit} worker slots",17,True)
        for index,key in enumerate(keys):
            arm=data[key]["arm"]
            name={"A":"C++","B":"Rust"}[arm]
            label(x+index*130,594,f"{name}  {data[key]['elapsed_s']:,.1f} s",10,True,colors[arm])
        for i,(field,title,fixed) in enumerate(rows):
            bottom=452-i*188
            label(x,bottom+129,title,11,True)
            vals=[[(b["t"],b[field]) for b in data[k]["bins"]] for k in keys]
            maxval=max(y for series in vals for _,y in series)
            ystep=4 if fixed or limit==16 else 2
            ymax=max(fixed or limit,ystep*math.ceil(maxval/ystep))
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
        bitmap.to_pil().save(output or default_output)
        bitmap.close();page.close()
    finally:pdf.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--generated",action="store_true")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    plot(args.root,args.generated,args.output)
