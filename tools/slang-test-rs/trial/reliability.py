"""Aggregate natural failures by local suite and arm while preserving separate RPC and case denominators."""
from collections import Counter
import json
from pathlib import Path
import re
def classify(msg):
    s=msg.lower()
    if "timed out" in s or "timeout" in s:return "timeout"
    if "worker start" in s or "worker containment" in s:return "start"
    if any(v in s for v in ("malformed","invalid response","oversized","duplicate","json","content-length")):return "protocol"
    if any(v in s for v in ("eof","truncated","worker write","broken pipe","connection")):return "lost"
    return "other"


def native_events(log):
    # Match the diagnostics from _executeRPCOnce. Concurrent writes may precede the
    # diagnostic on the same line, so a line-start anchor would lose incidents.
    return dict(
        native_loss_reports=len(re.findall(r"test server lost in \w+ on request #\d+",log)),
        native_timeout_reports=len(re.findall(r"test server did not answer in \w+ on request #\d+",log)),
        native_send_failure_reports=len(re.findall(r"test server could not be sent to in \w+ on request #\d+",log)),
        native_protocol_reports=log.count("JSON RPC protocol error:"),
        native_start_failure_reports=log.count("no test server could be spawned, so this test never ran"),
        native_loss_replays=log.count("retrying once on a freshly spawned test server"),
        native_exit_status_reports=dict(Counter(re.findall(r"server exited with status (-?\d+)",log))),
        native_signal_reports=dict(Counter(re.findall(r"server killed by signal (\d+)",log))),
        native_pending_reports=log.count("failed(pending retry) '"),
        aborted="Stopped scheduling new tests" in log,
    )


def audit(root):
    data={}
    runs = [*root.glob("local-*-*"), *root.glob("repeat-windows-*"), *root.glob("repeat-linux-*")]
    for d in sorted(runs):
        if not d.is_dir() or not (d/"inputs.json").exists():continue
        row={}
        if (d/"A.json").exists():
            s=(d/"A.log").read_text(encoding="utf-8",errors="replace")
            row["A"]=dict(**native_events(s),
              denominator="native console omits successful RPCs",measurement=json.loads((d/"A.json").read_text()))
        for arm in "BC":
            if not (d/(arm+".json")).exists():continue
            rpc=starts=stops=attempts=retry_passes=replayed_replies=0
            failures=Counter();first=Counter();final=Counter();recycles=Counter();sample=[]
            with (d/(arm+"-events.jsonl")).open(encoding="utf-8") as file:
                for line in file:
                    e=json.loads(line);kind=e["event"]
                    if kind=="rpc":
                        rpc+=1
                        if e["error"]:
                            failures[classify(e["error"])]+=1
                            sample.append({k:e.get(k) for k in ("case","previous","pid","ordinal","transport","error","worker_exit")})
                        elif e.get("transport",1)>1:
                            replayed_replies+=1
                    elif kind=="transport_failure":
                        failures["start"]+=1
                        sample.append({k:e.get(k) for k in ("case","transport","error")})
                    elif kind=="worker_start":starts+=1
                    elif kind=="worker_stop":
                        stops+=1
                        recycles[e["reason"] if e["reason"] in ("batch boundary","phase complete") else "fault"]+=1
                    elif kind=="attempt":
                        attempts+=1
                        if e["attempt"]==1:first[e["status"]]+=1
                        elif e["status"]=="passed":retry_passes+=1
                    elif kind=="final":final[e["status"]]+=1
            measurement=json.loads((d/(arm+".json")).read_text())
            remaining=measurement["surviving_descendants"]
            survivors=len(remaining) if isinstance(remaining,list) else remaining
            events_per_case={k:failures[k] for k in ("lost","protocol","timeout","start","other")}
            events_per_case.update(outer_retries_passed=retry_passes,replayed_rpc_replies=replayed_replies,
                                   descendants_at_cutoff=survivors)
            row[arm]=dict(rpc_attempts=rpc,case_attempts=attempts,first=first,final=final,outer_retries_passed=retry_passes,
                replayed_rpc_replies=replayed_replies,observed_worker_exits=dict(Counter(f["worker_exit"] for f in sample if f.get("worker_exit"))),
                worker_starts=starts,worker_stops=stops,worker_stop_reasons=recycles,faults=failures,
                faults_per_10000_rpc={k:round(v*10000/rpc,2)for k,v in failures.items() if k!="start"} if rpc else {},
                per_10000_case_attempts={k:round(v*10000/attempts,2) for k,v in events_per_case.items()} if attempts else {},
                fault_records=sample,measurement=measurement)
        data[d.name]=row
    (root/"reliability.json").write_text(json.dumps(data,indent=2))
if __name__=="__main__":
    import sys
    audit(Path(sys.argv[1]))
