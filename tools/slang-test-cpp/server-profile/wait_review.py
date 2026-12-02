"""Join the native input-wait intervals to in-flight requests and matched resource windows."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from contextlib import nullcontext
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from ledger import ledger
from profile_run import read
from results import compare_console_signals
from trace_analysis import trace_rows
from archive_evidence import bundle

NS = 10**9


def stamp(event):
    return event["run"] + 1000*event["us"]


def overlap(a,b,c,d):
    return max(0,min(b,d)-max(a,c))


class Arm:
    def __init__(self, path):
        self.path = path
        run = self.run = read(path/"run/run.json")
        protocol = read(path/"run/protocol.json")
        assert run["job_affinity_mask"] == protocol["mask"] == "0xc03c03" and run["remaining_after_cleanup"] == 0
        self.launch = run["launch_utc_ns"]
        self.cpu = [(self.launch,0.)] + [(self.launch+round(r["t_s"]*NS),r["tree_cpu_s"])
                                         for r in read(path/"run/run.activity.json")]
        self.resources = list(trace_rows(path/"resources.jsonl"))
        self.files, self.calls = [], []
        self.slots = protocol["worker_ceiling"]
        self.queue = [(self.launch,0,0)]
        active = depth = 0
        dispatch = {}
        complete = False
        for e in trace_rows(path/"run/events.jsonl"):
            kind,t = e["event"],stamp(e)
            if kind == "discovery_complete":
                complete = True
            if kind == "queued" and not complete:
                self.files.append((t,e["group"]))
            if kind in ("queued","admitted","group_done"):
                depth = e.get("queued",depth)
                active += (kind=="admitted")-(kind=="group_done")
                assert 0<=active<=self.slots
                self.queue.append((t,depth,active))
            if kind == "dispatch":
                dispatch[e["request"]] = e
            elif kind in ("ack","worker_fault","output_error") and e.get("request") in dispatch:
                d = dispatch.pop(e["request"])
                self.calls.append((stamp(d),t,d,e))
        assert not dispatch
        self.native = {}
        self.births = defaultdict(set)
        self.waits, self.ends = {}, {}
        for folder in ("waits","requests"):
            for p in (path/folder).iterdir():
                pid,ft = map(int,p.stem.split("-"))
                lifetime = (pid,(ft-116444736000000000)*100)
                self.births[pid].add(lifetime[1])
                with p.open(encoding="utf-8",newline="") as src:
                    if folder == "waits":
                        rows = [(int(r["start_ns"]),int(r["end_ns"]),int(r["requested_ms"]))
                                for r in csv.DictReader(src) if r.get("requested_ms")]
                        assert all(l<=r for l,r,_ in rows)
                        assert all(a[1]<=b[0] for a,b in zip(rows,rows[1:]))
                        self.waits[lifetime] = rows
                        self.ends[lifetime] = [r for l,r,delay in rows]
                    else:
                        for row in csv.DictReader(src,delimiter="\t"):
                            if row.get("write_us") and int(row["id"])>=0:
                                self.native[lifetime,int(row["id"])] = row
        self.births = {k:sorted(v) for k,v in self.births.items()}

    def cpu_at(self,t):
        i = bisect_left(self.cpu,(t,-1))
        if self.cpu[i][0] == t:
            return self.cpu[i][1]
        a,x = self.cpu[i-1]
        b,y = self.cpu[i]
        return x+(y-x)*(t-a)/(b-a)

    def inputs(self,start,end,rows=None):
        sums, delays, kinds = Counter(), Counter(), Counter()
        one_ms_sleeps = {}
        for l,r,d,ack in self.calls:
            width = overlap(l,r,start,end)
            if not width:
                continue
            pid,rid = d["pid"],d["request"]
            births = self.births.get(pid,[])
            i = bisect_right(births,l)-1
            life = (pid,births[i]) if i>=0 else None
            sums["rpc_ns"] += width
            sums["requests"] += 1
            native = self.native.get((life,rid))
            if not native or ack["event"] != "ack":
                sums["unjoined_ns"] += width
                continue
            sums["joined"] += 1
            begin = int(native["begin_unix_ns"])
            native_end = begin+1000*int(native["total_us"])
            sums["service_ns"] += overlap(max(l,start),min(r,end),begin,native_end)
            if start <= begin <= native_end <= end:
                for stage in ("compile","compiler_args","native_tool_other","native_unit","lookup",
                              "global_session","protocol","convert_result","serialize","write"):
                    sums["stage_"+stage] += int(native[stage+"_us"])
                sums["whole_service_count"] += 1
            kinds[native["kind"]] += 1
            # The ACK is logged after decoding and any verification. Subtracting the
            # three rounded-down wire durations gives an upper bound on write completion.
            # Leave a further 10 microseconds for event timestamp quantization and clock alignment.
            latest_write = r+10_000-1000*sum(ack[k] for k in ("first_byte_after_write_us","read_after_first_byte_us","decode_us"))
            a,b = max(start,l,latest_write),min(end,r,begin)
            lower = all_in_rpc = 0
            waits = self.waits.get(life,[])
            j = bisect_right(self.ends.get(life,[]),max(start,l))
            while j < len(waits) and waits[j][0]<min(end,r):
                x,y,delay = waits[j]
                inside = overlap(max(start,l),min(end,r),x,y)
                after = overlap(a,b,x,y)
                all_in_rpc += inside
                lower += after
                delays[delay] += after
                if delay == 1 and after:
                    one_ms_sleeps[life,x] = (y-x)/1e6
                j += 1
            sums["input_wait_in_rpc_ns"] += all_in_rpc
            sums["after_write_input_wait_lower_ns"] += lower
            sums["calls_with_postwrite_wait"] += (lower>0)
            if rows is not None:
                rows.append(dict(pid=pid,created_ns=life[1],request=rid,case=d["case"],kind=native["kind"],
                                 dispatch_ns=l,ack_ns=r,native_begin_ns=begin,native_end_ns=native_end,
                                 latest_write_end_ns=latest_write,overlap_ns=width,input_wait_in_rpc_ns=all_in_rpc,
                                 after_write_input_wait_lower_ns=lower))
        durations = sorted(one_ms_sleeps.values())
        quantiles = {f"p{q}":durations[round((len(durations)-1)*q/100)] for q in (50,95)} if durations else {}
        return sums,delays,kinds,quantiles

    def window(self,a,b,rows=None):
        width = b-a
        assert width>0
        sums,delays,kinds,sleep_ms = self.inputs(a,b,rows)
        rpc = sums["rpc_ns"]
        states = Counter()
        disk, nvml = Counter(), 0.
        gpu_engine = gpu_positive = disk_coverage = gpu_coverage = nvml_coverage = 0
        covered_gpu_context = 0
        logical, direct_io = Counter(), Counter()
        disk_read_intervals = max_read_latency = 0.
        reqs = defaultdict(list)
        for l,r,d,_ in self.calls:
            if overlap(l,r,a,b):
                reqs[d["pid"]].append((l,r))
        for prev,cur in zip(self.resources,self.resources[1:]):
            left,right = prev["end_ns"],cur["end_ns"]
            dt = overlap(left,right,a,b)
            if not dt:
                continue
            counters = cur["counters"]
            if all(len(counters[k].get("values",{}))==1 for k in ("read_Bps","write_Bps","queue")):
                disk_coverage += dt
                for key in ("read_Bps","write_Bps","queue"):
                    disk[key] += dt*next(iter(counters[key]["values"].values()))
                disk_read_intervals += dt*any(counters["read_Bps"]["values"].values())
                max_read_latency = max(max_read_latency,*counters["read_s"].get("values",{}).values(),0.)
            gpu = counters["gpu"]
            if gpu.get("valid",0):
                gpu_coverage += dt
                pct = sum(gpu["values"].values())
                gpu_engine += dt*pct
                gpu_positive += dt*bool(pct)
                covered_gpu_context += dt*bool(gpu["values"])
            if cur["nvidia"] and "gpu_busy_percent" in cur["nvidia"][0]:
                nvml += dt*cur["nvidia"][0]["gpu_busy_percent"]
                nvml_coverage += dt
            for pid,p in cur["tree"].items():
                last = prev["tree"].get(pid)
                if last and last["created"] == p["created"]:
                    for k in ("read_bytes","write_bytes","hard_faults"):
                        delta = (p[k]-last[k])*dt/(right-left)
                        logical[k] += delta
                        if int(pid) in reqs:
                            direct_io[k] += delta
                t = cur["process_ns"]
                if a<=t<b and any(l<=t<r for l,r in reqs.get(int(pid),[])):
                    state = ("wait-"+str(p["reason"])) if p["state"]==5 else ("state-"+str(p["state"]))
                    states[state] += 1
        empty = spare = 0
        for (l,q,busy),(r,_,_) in zip(self.queue,self.queue[1:]):
            if q==0:
                dt = overlap(l,r,a,b)
                empty += dt
                spare += dt*(busy<self.slots)
        return dict(start_s=(a-self.launch)/NS,end_s=(b-self.launch)/NS,wall_s=width/NS,
                    mean_cores=(self.cpu_at(b)-self.cpu_at(a))/(width/NS),queue_empty_s=empty/NS,
                    queue_empty_and_slot_free_s=spare/NS,
                    rpc_slot_s=rpc/NS, mean_inflight=rpc/width, native_service_slot_s=sums["service_ns"]/NS,
                    input_wait_in_rpc_slot_s=sums["input_wait_in_rpc_ns"]/NS,
                    postwrite_wait_lower_slot_s=sums["after_write_input_wait_lower_ns"]/NS,
                    postwrite_wait_lower_fraction=sums["after_write_input_wait_lower_ns"]/rpc if rpc else None,
                    unjoined_slot_s=sums["unjoined_ns"]/NS,requests=sums["requests"],joined_requests=sums["joined"],
                    requests_with_postwrite_input_wait=sums["calls_with_postwrite_wait"],
                    whole_native_calls=sums["whole_service_count"],
                    whole_call_stage_slot_s={k[6:]:v/1e6 for k,v in sums.items() if k.startswith("stage_")},
                    wait_lower_slot_s_by_requested_ms={str(k):v/NS for k,v in delays.items() if v},
                    observed_one_ms_sleep_duration_ms=sleep_ms,
                    native_kinds=kinds,inflight_main_thread_samples=states,
                    storage_coverage=disk_coverage/width,storage_read_MBps=disk["read_Bps"]/max(1,disk_coverage)/1e6,
                    storage_write_MBps=disk["write_Bps"]/max(1,disk_coverage)/1e6,storage_queue=disk["queue"]/max(1,disk_coverage),
                    storage_read_nonzero_interval_s=disk_read_intervals/NS,max_sample_mean_storage_read_ms=max_read_latency*1000,
                    tree_logical_io_and_fault_deltas=logical,direct_worker_logical_io_and_fault_deltas=direct_io,
                    gpu_counter_coverage=gpu_coverage/width,
                    tree_gpu_context_coverage=covered_gpu_context/width,tree_gpu_engine_sum_pct=gpu_engine/max(1,gpu_coverage),
                    tree_gpu_nonzero_interval_s=gpu_positive/NS,nvml_device_busy_pct=nvml/max(1,nvml_coverage))


def review(root,out,baseline):
    out.mkdir(parents=True,exist_ok=True)
    reports = {}
    for key in ("4-poll","8-wake","8-poll","4-wake"):
        path = root/key
        arm = Arm(path)
        first,last = arm.files[0][0],arm.files[-1][0]
        starts = range(arm.launch+5*NS,last-5*NS,5*NS)
        trough = min(starts,key=lambda t:arm.cpu_at(t+5*NS)-arm.cpu_at(t))
        ledger(path/"run")
        stock = baseline/f"generated-{key.split('-')[0]}-r1-stock"
        with gzip.open(out/(key+"-differences.jsonl.gz"),"wt",encoding="utf-8") as diffs:
            comparison = compare_console_signals(stock,path/"run",diffs)
        assert arm.run["exit_code"]==1
        rows = []
        windows = dict(tail=arm.window(arm.files[-2000][0],last,rows),
                       lowest_file_bin=arm.window(trough,trough+5*NS),
                       early_control=arm.window(arm.launch+5*NS,arm.launch+15*NS))
        with gzip.open(out/(key+"-requests.jsonl.gz"),"wt",encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row)+"\n")
        samples = []
        for l in range(first,last,NS):
            samples.append(arm.window(l,min(last,l+NS)))
        (out/(key+"-timeline.json")).write_text(json.dumps(samples))
        reports[key]=dict(windows=windows,wall_s=arm.run["parent_wall_s"],
                          file_count=len(arm.files),order_sha256=hashlib.sha256("\n".join(f for _,f in arm.files).encode()).hexdigest(),
                          launch_ns=arm.launch,empty_ns=arm.launch+round(arm.run["verified_tree_empty_s"]*NS),
                          cases=read(path/"run/cases-summary.json"),matched_stock=comparison,
                          cases_sha256=hashlib.sha256((path/"run/cases.jsonl").read_bytes()).hexdigest(),
                          remaining=arm.run["remaining_after_cleanup"])
        (out/"results.json").write_text(json.dumps(reports,indent=2))
        print(key,windows["tail"],flush=True)
        files=[p for p in path.rglob("*") if p.is_file() and p.name!="sampler-stop"]
        bundle(out/(key+".zip"),files,path)
    assert len({v["order_sha256"] for v in reports.values()})==1
    intervals=sorted((r["launch_ns"],r["empty_ns"]) for r in reports.values())
    assert all(a[1]<b[0] for a,b in zip(intervals,intervals[1:]))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("root","out","baseline"):
        p.add_argument(key,type=Path)
    p.add_argument("--harness",type=Path,default=HERE.parents[3]/"slang-rust-trial/tools/slang-test-rs/trial",
                   help="Use the local timing mutex when the workstation harness is present")
    args=p.parse_args()
    lock = nullcontext()
    if (args.harness/"host_lock.py").is_file():
        sys.path.append(str(args.harness))
        from host_lock import local_experiment
        lock = local_experiment()
    with lock:
        review(args.root,args.out,args.baseline)
