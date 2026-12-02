"""Plot measured file-phase CPU, peer waits, physical disk and GPU counters on the same clock."""
import argparse
import json
import math
from pathlib import Path
from reportlab.graphics import renderPDF
from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
from reportlab.lib.colors import HexColor
import pypdfium2 as pdfium


def plot(src,out):
    d=Drawing(990,650)
    ink,muted,grid,shade = map(HexColor,("#243447","#52677a","#d8e1e9","#f6e8cd"))
    blue,orange = map(HexColor,("#326498","#b7552d"))
    def label(x,y,s,n=9,color=ink,bold=False):
        d.add(String(x,y,s,fontName="Helvetica-Bold" if bold else "Helvetica",fontSize=n,fillColor=color))
    d.add(Rect(0,0,990,650,fillColor=HexColor("#ffffff"),strokeColor=None))
    label(38,615,"What the native workers did during file discovery",22,bold=True)
    label(38,593,"Generated suite on eight physical cores, polling enabled. One-second intervals. Shading marks the final 2,000 file-group arrivals.",11)
    summary=json.loads((src/"results.json").read_bytes())
    for col,slots in enumerate((4,8)):
        key=f"{slots}-poll"
        x=55+col*485
        rows=json.loads((src/(key+"-timeline.json")).read_bytes())
        tail=summary[key]["windows"]["tail"]
        label(x,555,f"{slots} test-servers",16,bold=True)
        for ri,(names,series) in enumerate([
            (("CPU cores used","Native calls in flight"),("mean_cores","mean_inflight")),
            (("Workers in input backoff after write, lower bound",),("wait",)),
            (("Disk reads, MB/s","Disk writes, MB/s"),("storage_read_MBps","storage_write_MBps")),
            (("GPU busy, device %","Suite GPU engine sum, %"),("nvml_device_busy_pct","tree_gpu_engine_sum_pct"))]):
            y=442-126*ri
            width,height=390,77
            xmax=math.ceil(rows[-1]["end_s"]/5)*5
            values=[[r["postwrite_wait_lower_slot_s"]/r["wall_s"] if k=="wait" else r[k] for r in rows] for k in series]
            highest=max(max(v) for v in values)
            if ri<=1:
                ymax=8 if ri==0 else slots
            elif ri==3:
                ymax=100*max(1,math.ceil(highest/100))
            else:
                scale=10**math.floor(math.log10(max(1,highest)))
                ymax=scale*math.ceil(max(1,highest)/scale)
            d.add(Rect(x+width*tail["start_s"]/xmax,y,width*tail["wall_s"]/xmax,height,fillColor=shade,strokeColor=None))
            for tick in (0,ymax/2,ymax):
                yy=y+height*tick/ymax
                d.add(Line(x,yy,x+width,yy,strokeColor=grid,strokeWidth=.5))
                label(x-25,yy-3,f"{tick:g}",8,muted)
            for tick in range(0,xmax+1,10):
                label(x+width*tick/xmax-4,y-11,str(tick),8,muted)
            for j,(name,vals) in enumerate(zip(names,values)):
                color=(blue,orange)[j]
                label(x+170*j,y+height+8,name,9,color,True)
                pts=[]
                for r,v in zip(rows,vals):
                    pts.extend((x+width*(r["start_s"]+r["end_s"])/2/xmax,y+height*v/ymax))
                d.add(PolyLine(pts,strokeColor=color,strokeWidth=1.5))
        label(x+124,34,"Seconds since coordinator launch",9)
    label(38,11,"Disk counters cover the fixture drive. GPU engine counters cover the measured process tree. CPU and in-flight requests have independent units.",9,muted)
    pdf=pdfium.PdfDocument(renderPDF.drawToString(d))
    page=pdf[0]
    bitmap=page.render(scale=1.6)
    bitmap.to_pil().save(out)
    bitmap.close()
    page.close()
    pdf.close()


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("review",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    plot(args.review,args.output)
