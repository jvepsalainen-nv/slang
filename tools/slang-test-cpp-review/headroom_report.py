"""Render observed worker occupancy, tree CPU and fixed-service scheduling bounds."""
import argparse
import json
from pathlib import Path


def chart(rows, target):
    from reportlab.graphics import renderPDF
    from reportlab.graphics.shapes import Drawing, Line, PolyLine, String
    from reportlab.lib.colors import HexColor
    import pypdfium2

    width, height = 750, 230 * len(rows) + 82
    drawing = Drawing(width, height)
    colors = [HexColor("#326498"), HexColor("#298571"), HexColor("#be572b")]
    def label(x, y, text, size=10):
        drawing.add(String(x, y, text, fontName="Helvetica", fontSize=size, fillColor=HexColor("#203142")))
    label(45, height-28, "Worker assignments and CPU use over the same run", 18)
    for i, text in enumerate(("Assigned groups / slots", "Outstanding native calls / slots", "Tree CPU / allocated cores")):
        x = 45 + 225*i
        drawing.add(Line(x, height-49, x+24, height-49, strokeColor=colors[i],strokeWidth=2))
        label(x+30, height-52, text)
    for i, (name, row) in enumerate(rows):
        top = height-94-i*230
        bottom, left, right = top-135, 75, 710
        label(45, top+15, f"{name}    |    {row['slots']} servers on {row['cores']} physical cores", 13)
        for pct in (0,25,50,75,100):
            y = bottom+(top-bottom)*pct/100
            drawing.add(Line(left,y,right,y,strokeColor=HexColor("#dce3e9")))
            label(43,y-3,f"{pct}%")
        for frac in (0,.25,.5,.75,1):
            label(left+frac*(right-left)-4, bottom-16, f"{frac*row['wall_s']:.0f}")
        label((left+right)/2-55, bottom-33,"Seconds since launch")
        for color, key, cap in zip(colors, ("slot_s","rpc_s","cpu_s"), (row["slots"],row["slots"],row["cores"])):
            points, elapsed = [], 0
            for b in row["five_second_bins"]:
                x = left+(elapsed+b["wall_s"]/2)/row["wall_s"]*(right-left)
                y = bottom+(top-bottom)*b[key]/(b["wall_s"]*cap)
                points.extend([x,y])
                elapsed += b["wall_s"]
            if len(points) >= 4:
                drawing.add(PolyLine(points,strokeColor=color,strokeWidth=1.6))
    with pypdfium2.PdfDocument(renderPDF.drawToString(drawing)) as doc:
        page = doc[0]
        bitmap = page.render(scale=1.5)
        bitmap.to_pil().save(target)
        bitmap.close()
        page.close()


def report(rows, out, labels, cohort, repeats=None, scaling=None):
    out.mkdir(parents=True, exist_ok=True)
    lines = ["# Scheduling headroom on the Windows workstation", "", cohort, "",
             "The clock runs from coordinator launch to parent exit. Worker occupancy counts admitted groups "
             "until group completion. Native calls are counted from dispatch through reply acknowledgement or fault. "
             "A call includes pipe I/O, native execution and result verification. Process-tree CPU includes the coordinator, test-servers and their descendants. "
             "An assigned group can be executing, waiting on a reply or waiting for a child or device. "
             "CPU use alone cannot distinguish those waits.", "",
             "| Suite | Cores | Servers | Wall s | Mean assigned slots | Mean outstanding native calls | Mean cores | All slots assigned, % of wall | ≥95% CPU, % of wall | CPU work / cores, s | Phase resource floor, s | Maximum saving at fixed costs, s |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    if repeats:
        primary = ["## Eight physical cores and eight servers", "",
                   "Each summary uses five complete runs of that suite. The headroom is actual wall time minus "
                   "the larger of the measured CPU-work and phase resource floors, computed per repetition. "
                   "The percentage in the last column allocates unused core-seconds according to worker state.", "",
                   "| Suite | Median wall s | Mean assigned slots, median | Mean outstanding native calls, median | Mean cores, median | Maximum scheduling gain, median s | Gain ceiling across runs | Unused CPU with every slot assigned, median |",
                   "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for item in repeats:
            s=item["ranges"]
            primary.append(f"| {item['suite'].capitalize()} | {s['wall_s']['median']:.2f} | {s['assigned']['median']:.2f} | "
                           f"{s['in_flight']['median']:.2f} | {s['cores']['median']:.2f} | {s['headroom_s']['median']:.2f} | "
                           f"{s['headroom_pct']['min']:.1f}–{s['headroom_pct']['max']:.1f}% | {s['idle_with_full_slots_pct']['median']:.1f}% |")
        primary += ["", "[Per-repetition observations and bounds](eight-core-repeats.json)", "",
                    "## Server sweeps and CI selections", ""]
        lines[6:6]=primary
        (out/"eight-core-repeats.json").write_text(json.dumps(repeats,indent=2),encoding="utf-8")
    if scaling:
        primary = ["## Scaling from one physical core", "",
                   "The linear reference is the measured one-core, one-server wall time divided by eight. "
                   "It assumes all work scales evenly and parallel execution incurs zero overhead. "
                   "The eight-core observation is the preselected first pair. It can miss that reference even when "
                   "the dispatcher continually has work assigned.", "",
                   "| Suite | One core s | Linear reference at eight s | Eight cores s | Speedup | Parallel efficiency | Extra tree CPU vs one core, s |",
                   "|---|---:|---:|---:|---:|---:|---:|"]
        for r in scaling:
            if r["cores"]==8:
                primary.append(f"| {r['suite'].capitalize()} | {r['single_core_wall_s']:.2f} | {r['linear_reference_s']:.2f} | "
                               f"{r['wall_s']:.2f} | {r['speedup']:.2f}× | {100*r['efficiency']:.1f}% | {r['extra_cpu_vs_single_core_s']:.2f} |")
        changes=sum(len(r["case_changes"])+len(r["changed_native_method_sequences"]) for r in scaling)
        primary += ["",f"Across the matched 1/2/4/8/16-core sweep, the case-history and native request-sequence audits "
                    f"recorded {changes} differences from the corresponding one-core run. CPU time measures time scheduled "
                    "on a processor, including kernel execution. Clock frequencies and contention can change with core count. "
                    "The 16-core configuration adds eight efficiency cores. [All strong-scaling points and checks](strong-scaling.json)", ""]
        lines[6:6]=primary
        (out/"strong-scaling.json").write_text(json.dumps(scaling,indent=2),encoding="utf-8")
    def cell(row, name):
        return row["states"].get(name, {}).get("unused_core_s", 0)
    for name,r in rows:
        w=r["wall_s"]
        full=r["states"].get("all_slots_assigned",{}).get("wall_s",0)
        lines.append(f"| {name} | {r['cores']} | {r['slots']} | {w:.2f} | {r['mean_assigned_slots']:.2f} | "
                     f"{r['mean_in_flight_rpcs']:.2f} | {r['mean_cores']:.2f} | {100*full/w:.1f} | {100*r['seconds_at_95pct_cpu']/w:.1f} | "
                     f"{r['cpu_floor_s']:.2f} | {r['phase_floor_s']:.2f} | "
                     f"{w-max(r['cpu_floor_s'],r['phase_floor_s']):.2f} |")
    lines += ["", "## Where unused core-seconds fell", "",
              "Windows Job Object CPU counters are sampled at about 250 ms. Each interval's CPU is apportioned "
              "uniformly over the overlapping admission states. Columns sum to allocated core-seconds minus "
              "measured CPU, within rounding. Signed estimates retain counter quantization. The empty-queue column "
              "includes discovery, transitions, serial retries and shutdown. Early discovery can change that column. "
              "Eligibility uses the queue, output reservations and device permits observed at that instant.", "",
              "| Suite | Servers | All slots assigned | Free slot, eligible group | Free slot, blocked queue | Free slot, empty queue | Total unused core-s |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for name,r in rows:
        unused=[cell(r,k) for k in ("all_slots_assigned","free_with_eligible_group","free_with_blocked_groups","free_no_queued_group")]
        lines.append(f"| {name} | {r['slots']} | "+" | ".join(f"{n:.2f}" for n in [*unused,sum(unused)])+" |")
    lines += ["", "## What reordering alone could save in the initial file phase", "",
              "The resource floor holds measured group durations fixed and allows every group to be ready at the start. "
              "It takes the maximum of total service divided by slots, longest group, device service divided by permits, "
              "and total service holding each exclusive path. The whole-run phase floor above sums the floors of the "
              "sequential file and native-unit phases. The separate CPU floor assumes the same CPU work. Both floors "
              "can overlap, so their maximum is the tighter joint bound. Neither proves an attainable runtime. "
              "The measured-release floor also respects each observed enqueue time. The feasible replay uses "
              "longest-ready-first ordering at those enqueue times, which themselves depend on the bounded queue. "
              "Contention or faster native execution can change group costs and total CPU work.", "",
              "| Suite | Servers | Observed s | Resource floor s | Max saving with earlier discovery s | Max saving at measured releases s | Feasible replay s |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for name,r in rows:
        p=r["phases"].get("files")
        if p:
            w=p["observed_s"]
            lines.append(f"| {name} | {r['slots']} | {w:.2f} | {p['resource_floor_s']:.2f} | {w-p['resource_floor_s']:.2f} | "
                         f"{w-p['measured_release_floor_s']:.2f} | {p['feasible_same_releases_s']:.2f} |")
    selected=[(name,r) for name,r in rows if r["arm"] in labels and r["invocation"]!="t4-only"]
    if selected:
        chart(selected,out/"worker-and-core-utilization.png")
        lines += ["", "Five-second time-weighted averages, including the final partial bin. The 95% CPU column "
                  "uses the same bins.", "", "![Assigned worker slots and used physical cores](worker-and-core-utilization.png)"]
    (out/"README.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    (out/"measurements.json").write_text(json.dumps([r for _,r in rows],indent=2),encoding="utf-8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("inputs",nargs="+",type=Path)
    parser.add_argument("--chart-arms",nargs="*",default=[])
    parser.add_argument("--cohort",required=True,help="Identify the measured builds and repetitions")
    parser.add_argument("--repeats",type=Path,help="Five repetitions from saved_headroom.py")
    parser.add_argument("--scaling",type=Path,help="One-core reference and audited matched runs from strong_scaling.py")
    args=parser.parse_args()
    rows=[]
    for path in args.inputs:
        value=json.loads(path.read_bytes())
        for row in value if isinstance(value,list) else [value]:
            name=row["arm"].split("-")[0].capitalize()
            if "nogpu" in row["arm"]:
                name+=" CPU CI"
            elif "-t4-" in row["arm"]:
                name+=" GPU CI selection"
            if row["invocation"]=="t4-only":
                name+=" (required follow-up)"
            rows.append((name,row))
    repeat_data=json.loads(args.repeats.read_bytes()) if args.repeats else None
    scaling_data=json.loads(args.scaling.read_bytes()) if args.scaling else None
    report(sorted(rows,key=lambda pair:(pair[0],pair[1]["slots"])),args.out,set(args.chart_arms),args.cohort,repeat_data,scaling_data)
