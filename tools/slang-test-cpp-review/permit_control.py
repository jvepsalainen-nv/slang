"""Verify that a queued native device group leaves capacity available to CPU groups."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

from ledger import ledger
from verify_schedule import ScheduleAudit


FILES = (
    "tests/autodiff-dstdlib/determinant.slang",
    "tests/autodiff-dstdlib/dstdlib-abs.slang",
    "tests/autodiff-dstdlib/dstdlib-atan2.slang",
    "tests/autodiff-dstdlib/dstdlib-clamp.slang",
    "tests/cross-compile/c-cross-compile.slang",
    "tests/cross-compile/cpp-resource.slang",
    "tests/glsl-intrinsic/intrinsic-texture.slang",
    "tests/cpu-program/pointer-basics.slang",
    "tests/cpu-program/pointer-deref.slang",
    "tests/cpu-program/string-passing.slang",
)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source","candidate","stock_arm","harness","out"):
        p.add_argument(name,type=lambda s:Path(s).resolve())
    args=p.parse_args()
    sys.path.append(str(args.harness))
    from host_lock import local_experiment
    from stage import stage
    from four_core_trial import performance_cores
    from trial_sampler import measure
    with local_experiment():
        args.out.mkdir(parents=True,exist_ok=False)
        fixture=Path(tempfile.mkdtemp(prefix="slang-device-admission-"))/"suite"
        stage(args.source,fixture)
        selected=args.out/"files.txt"
        selected.write_text("\n".join(FILES)+"\n")
        trace=args.out/"events.jsonl"
        command=[str(args.candidate),"-use-test-server","-server-count","4",
                 "--cpp-schedule","resources","--cpp-device-permits","1",
                 "--cpp-events",str(trace),"-include-list",str(selected)]
        mask=sum(1<<n for n in performance_cores(8)[1])
        measure(fixture,args.out/"run",command,affinity=mask,deadline_s=180)
        cases=ledger(args.out)
        with (args.stock_arm/"cases.jsonl").open(encoding="utf-8") as stream:
            baseline={r["case"]:r for r in map(json.loads,stream)
                      if any(r["case"]==f or r["case"].startswith((f+".",f+" (")) for f in FILES)}
        differences = [case for case in sorted(cases.keys()|baseline.keys())
                       if cases.get(case)!=baseline.get(case)]
        audit=ScheduleAudit(4,1)
        concurrent=0
        peak_cpu=0
        with trace.open(encoding="utf-8") as stream:
            for event in map(json.loads,stream):
                audit.observe(event)
                if event["event"]!="admitted":
                    continue
                cpu=sum(not audit.device[g] for g,_ in audit.active.values())
                if len(audit.active)>cpu and any(audit.device[g] for g in audit.queued):
                    peak_cpu=max(peak_cpu,cpu)
                    concurrent+=int(not audit.device[event["group"]])
        result=audit.finish(set(cases))
        metrics=json.loads((args.out/"run.json").read_bytes())
        summary=dict(command=command,reference=args.stock_arm.name,cases=len(cases),differences=differences,
            worker_slots=4,device_permits=1,cpu_admissions_while_device_held_and_another_queued=concurrent,
            peak_concurrent_cpu_groups_during_device_contention=peak_cpu,schedule=result,
            exit=metrics["exit_code"],remaining_after_cleanup=metrics["remaining_after_cleanup"])
        (args.out/"summary.json").write_text(json.dumps(summary,indent=2))
        print(json.dumps(summary))
        return int(bool(differences or result["errors"] or not concurrent or not cases or
                        metrics["remaining_after_cleanup"] or metrics.get("supervisor_intervention")))


if __name__=="__main__":
    raise SystemExit(main())
