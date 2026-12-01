"""Make the three-way runtime chart with ReportLab's LinePlot and PDFium rasterization."""
import json
import math
from pathlib import Path
from reportlab.graphics import renderPDF
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor
import pypdfium2 as pdfium


def plot(root):
    data=json.loads((root/"runtime-activity.json").read_text())
    width,height=1010,735
    drawing=Drawing(width,height)
    drawing.add(Rect(0,0,width,height,fillColor=HexColor("#ffffff"),strokeColor=None))
    def label(x,y,s,size=10,bold=False,color="#223247"):
        drawing.add(String(x,y,s,fontName="Helvetica-Bold" if bold else "Helvetica",fontSize=size,fillColor=HexColor(color)))
    label(45,698,"How much work ran in parallel?",25,True)
    label(45,675,"Full Windows default suite  /  24 logical CPUs  /  five-second averages from 250 ms scheduler snapshots",12)
    colors={"A":"#326498","B":"#be572b","S":"#007866"}
    for i,(arm,s) in enumerate((("A","Stock C++"),("B","Independent Rust"),("S","Ellie's STI"))):
        x=45+i*190;drawing.add(Line(x,648,x+24,648,strokeColor=HexColor(colors[arm]),strokeWidth=2.4))
        label(x+30,644,s.replace("’","'"),11)
    rows=[("cores","CPU core-equivalents used",24),
          ("worker_running","Native worker groups on CPU",None),
          ("worker_cpu_active_interval","Native worker groups receiving CPU in each interval",None)]
    def interrupted(k):
        return ((root/"ellie-full"/(k+".stop-request.json")).is_file() or
                k=="S16-cold" and (root/"ellie-full"/"intervention.json").is_file())
    panels=[]
    for limit in (8,16):
        keys=[key for key,v in data.items() if v["workers"]==limit and v["arm"]!="S"]
        options=[k for k in (f"S{limit}-warm-argv-capped",f"S{limit}-warm",f"S{limit}-filtered-cold",f"S{limit}-cold") if k in data]
        sti=next((k for k in options if not interrupted(k)),options[0] if options else None)
        if sti:keys.append(sti)
        panels.append((limit,keys,sti))
    longest=max(data[key]["elapsed_s"] for _,keys,_ in panels for key in keys)
    xtick=max(30,math.ceil(longest/5/30)*30)
    xmax=xtick*math.ceil(longest/xtick)
    for column,(limit,keys,sti) in enumerate(panels):
        if not keys:continue
        x=57+column*500
        label(x,611,f"{limit} worker slots",17,True)
        if sti:
            state=sti.partition("-")[2]
            condition={"warm-argv-capped":"warm cache, shorter batches",
                       "filtered-cold":"empty cache, warning filtered",
                       "cold":"empty cache","warm":"warm cache"}.get(state,state)
            if interrupted(sti):
                condition+=" (interrupted)"
            label(x+145,612,"STI: "+condition,10,color=colors["S"])
        for index,key in enumerate(sorted(keys,key=lambda k:data[k]["arm"])):
            arm=data[key]["arm"]
            name={"A":"C++","B":"Rust","S":"STI"}[arm]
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
    label(45,18,"Worker groups include native test-server descendants. A request can be in flight while its worker waits on a GPU.",10)
    pdf=pdfium.PdfDocument(renderPDF.drawToString(drawing))
    try:
        page=pdf[0];bitmap=page.render(scale=1.6)
        bitmap.to_pil().save(root/"runtime-activity.png")
        bitmap.close();page.close()
    finally:pdf.close()


if __name__=="__main__":
    import sys
    plot(Path(sys.argv[1]))
