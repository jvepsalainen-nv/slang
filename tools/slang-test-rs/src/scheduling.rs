use crate::{native::FileCheck, plan::Case, runner::Worker, Options};
use serde_json::{json, Value};
use std::collections::VecDeque;
use std::sync::{
    atomic::{AtomicBool, AtomicUsize, Ordering},
    mpsc::Sender,
    Condvar, Mutex,
};

struct Work {
    case: Case,
    prerequisite: bool,
    attempt: u32,
}
struct Scheduler<'a> {
    opts: &'a Options,
    checker: &'a FileCheck,
    log: &'a Sender<Value>,
    mask: u32,
    backends: u32,
    gpu: Mutex<usize>,
    cpu: Mutex<usize>,
    capacity: Condvar,
    cpu_capacity: Condvar,
    consecutive: AtomicUsize,
    abort: AtomicBool,
}
impl Scheduler<'_> {
    fn phase(&self, groups: Vec<Vec<Work>>, track_failures: bool) -> Vec<Vec<Work>> {
        let pending = Mutex::new(Vec::new());
        let queue = Mutex::new(VecDeque::from(groups));
        std::thread::scope(|scope| {
            for _ in 0..self.opts.workers {
                scope.spawn(||{
                    let mut worker=Worker{options:self.opts,checker:self.checker,log:self.log.clone(),server:None,mask:self.mask,backends:self.backends};
                    let mut batch=0;
                    loop{
                        let Some(group)=queue.lock().unwrap().pop_front() else{break};
                        let mut retry_group=Vec::new();
                        for mut work in group{
                            let c=&work.case;
                            if self.abort.load(Ordering::Acquire){
                                let status=if work.attempt==1{"aborted"}else{"failed"};
                                self.log.send(json!({"event":"final","case":c.id,"status":status,"reason":"aborted after 32 consecutive file failures","pending_retry":work.attempt>1})).unwrap();
                                continue;
                            }
                            let gpu=c.required & (1|2|4|8|32|64)!=0;
                            let(pool,capacity,limit)=if gpu{(&self.gpu,&self.capacity,self.opts.gpu_limit)}else{(&self.cpu,&self.cpu_capacity,self.opts.cpu_limit)};
                            {let count=pool.lock().unwrap();let mut count=capacity.wait_while(count,|n|*n>=limit).unwrap();*count+=1;}
                            let res=worker.run(c,work.prerequisite);
                            *pool.lock().unwrap()-=1;capacity.notify_one();
                            let mut reason=res.as_ref().err().cloned().unwrap_or_default();
                            let status=match res{
                                Ok("ignored") if work.attempt>1=>{reason="retry ignored a previous failure".into();"failed"}
                                Ok(s)=>s,
                                Err(_) if reason.starts_with("unimplemented")=>"gap",
                                Err(_) if !reason.starts_with("transport")&&self.opts.expected.contains(&c.id)=>"expected-failure",
                                Err(_)=>"failed",
                            };
                            self.log.send(json!({"event":"attempt","case":c.id,"attempt":work.attempt,"status":status,"reason":reason})).unwrap();
                            if track_failures{
                                if status=="passed"{self.consecutive.store(0,Ordering::SeqCst)}
                                else if status=="failed"&&self.consecutive.fetch_add(1,Ordering::SeqCst)+1>=32{self.abort.store(true,Ordering::Release)}
                            }
                            if status=="failed"&&self.opts.retry&&work.attempt==1&&!reason.starts_with("transport"){
                                work.attempt+=1;retry_group.push(work)
                            }else{
                                self.log.send(json!({"event":"final","case":c.id,"status":status,"reason":reason})).unwrap();
                            }
                            batch+=1;
                        }
                        if !retry_group.is_empty(){pending.lock().unwrap().push(retry_group)}
                        if self.opts.batch>0&&batch>=self.opts.batch{worker.close("batch boundary");batch=0}
                    }
                    worker.close("phase complete");
                });
            }
        });
        pending.into_inner().unwrap()
    }
}
pub fn run(
    o: &Options,
    checker: &FileCheck,
    log: &Sender<Value>,
    mask: u32,
    backends: u32,
    files: Vec<Vec<Case>>,
    units: Vec<Vec<Case>>,
) {
    let scheduler = Scheduler {
        opts: o,
        checker,
        log,
        mask,
        backends,
        gpu: Mutex::new(0),
        cpu: Mutex::new(0),
        capacity: Condvar::new(),
        cpu_capacity: Condvar::new(),
        consecutive: AtomicUsize::new(0),
        abort: AtomicBool::new(false),
    };
    let prepare = |groups: Vec<Vec<Case>>| {
        groups
            .into_iter()
            .map(|g| {
                let has_api = g.iter().any(|c| !c.disabled && c.required & mask != 0);
                g.into_iter()
                    .map(|c| Work {
                        prerequisite: has_api && c.cmd == "COMPILE",
                        case: c,
                        attempt: 1,
                    })
                    .collect()
            })
            .collect()
    };
    let pending_files = scheduler.phase(prepare(files), true);
    let pending_units = scheduler.phase(prepare(units), false);
    scheduler.phase(pending_units, false);
    scheduler.phase(pending_files, false);
}
