mod check;
mod native;
mod plan;
mod rpc;
mod runner;
use plan::{Case, ROUTES};
use serde_json::{json, Value};
use std::{
    collections::{HashSet, VecDeque},
    env, fs,
    io::{BufWriter, Write},
    path::PathBuf,
    sync::{mpsc, Mutex},
    thread,
    time::Duration,
};
struct Options {
    bin: PathBuf,
    root: PathBuf,
    events: Option<PathBuf>,
    workers: usize,
    batch: usize,
    gpu_limit: usize,
    timeout: u64,
    api: u32,
    synth: u32,
    compile: bool,
    cache: bool,
    debug: bool,
    dry: bool,
    retry: bool,
    opt: String,
    prefixes: Vec<String>,
    exclude: Vec<String>,
    expected: Vec<String>,
    categories: Vec<String>,
    excluded_categories: Vec<String>,
}
fn list(file: &str) -> Result<Vec<String>, String> {
    let s = fs::read_to_string(file).map_err(|e| format!("{file}: {e}"))?;
    Ok(s.lines()
        .map(|l| l.split('#').next().unwrap().trim())
        .filter(|s| !s.is_empty())
        .map(String::from)
        .collect())
}
impl Options {
    fn parse() -> Result<Self, String> {
        let mut o = Self {
            bin: env::var_os("SLANG_TEST_BIN")
                .map(PathBuf::from)
                .unwrap_or_default(),
            root: "tests".into(),
            events: None,
            workers: 1,
            batch: 0,
            gpu_limit: usize::MAX,
            timeout: 300,
            api: 255,
            synth: 255,
            compile: true,
            cache: true,
            debug: false,
            dry: false,
            retry: true,
            opt: "-O0".into(),
            prefixes: vec![],
            exclude: vec![],
            expected: vec![],
            categories: vec![],
            excluded_categories: vec![],
        };
        let mut it = env::args().skip(1);
        while let Some(k) = it.next() {
            let mut val = || it.next().ok_or_else(|| format!("{k} requires a value"));
            let number = |v: String| {
                v.parse::<usize>()
                    .ok()
                    .filter(|n| *n > 0)
                    .ok_or_else(|| format!("invalid {k}: {v}"))
            };
            match k.as_str() {
                "--bin-dir" | "-bin-dir" => o.bin = val()?.into(),
                "-test-dir" => o.root = val()?.into(),
                "--events" => o.events = Some(val()?.into()),
                "-server-count" => o.workers = number(val()?)?,
                "--batch-size" => o.batch = number(val()?)?,
                "--gpu-workers" => o.gpu_limit = number(val()?)?,
                "--timeout-seconds" => o.timeout = number(val()?)? as u64,
                "-api" | "-synthesizedTestApi" => {
                    let v = val()?;
                    let mask = if k == "-api" {
                        &mut o.api
                    } else {
                        &mut o.synth
                    };
                    *mask = if v.starts_with(['+', '-']) {
                        plan::api_expr(&format!(
                            "{}{}",
                            ROUTES
                                .iter()
                                .filter(|r| r.1 & *mask != 0 && r.0 != "glsl")
                                .map(|r| r.0)
                                .collect::<Vec<_>>()
                                .join("+"),
                            v
                        ))?
                    } else {
                        plan::api_expr(&v)?
                    }
                }
                "-compile-test" | "-cache-rhi-device" => {
                    let v = val()?.parse::<bool>().map_err(|_| format!("invalid {k}"))?;
                    if k == "-compile-test" {
                        o.compile = v
                    } else {
                        o.cache = v
                    }
                }
                "-dry-run" => o.dry = true,
                "-enable-debug-layers" => {
                    o.debug = val()?
                        .parse::<bool>()
                        .map_err(|_| "invalid debug-layer flag")?
                }
                "-disable-retries" => o.retry = false,
                "-use-test-server" => (),
                "-expected-failure-list" => o.expected.extend(list(&val()?)?),
                "-include-list" => o.prefixes.extend(list(&val()?)?),
                "-exclude-list" | "-skip-list" => o.exclude.extend(list(&val()?)?),
                "-exclude-prefix" => o.exclude.push(val()?),
                "-category" => o.categories.push(val()?),
                "-exclude" => o.excluded_categories.push(val()?),
                "-O0" | "-O1" | "-O2" | "-O3" => o.opt = k,
                s if !s.starts_with('-') => o.prefixes.push(s.replace('\\', "/")),
                _ => return Err(format!("unsupported option {k}")),
            }
        }
        if o.bin.as_os_str().is_empty() {
            return Err("set SLANG_TEST_BIN or pass --bin-dir".into());
        }
        o.bin = o.bin.canonicalize().map_err(|e| e.to_string())?;
        let platform = if cfg!(target_os = "windows") {
            255 & !8
        } else if cfg!(target_os = "macos") {
            255 & !(2 | 4 | 32)
        } else {
            255 & !(2 | 4 | 8)
        };
        o.api &= platform;
        o.synth &= o.api;
        Ok(o)
    }
}
fn matches_key(c: &Case, key: &str) -> bool {
    c.id == key || c.file.starts_with(key) || c.numbered() == key || c.stem == key
}
fn selected(c: &Case, o: &Options) -> bool {
    let cat = |s: &str| {
        s == "full"
            || c.cats.iter().any(|k| {
                k == s
                    || s == "quick" && k == "smoke"
                    || s == "cuda" && k == "optix"
                    || s == "wave" && k.starts_with("wave-")
            })
    };
    (o.prefixes.is_empty() || o.prefixes.iter().any(|p| matches_key(c, p)))
        && !o.exclude.iter().any(|p| matches_key(c, p))
        && (o.categories.is_empty() || o.categories.iter().any(|p| cat(p)))
        && !o.excluded_categories.iter().any(|p| cat(p))
}
fn execute() -> Result<i32, String> {
    let o = Options::parse()?;
    let mut paths = vec![o.bin.clone()];
    if let Some(v) = env::var_os("PATH") {
        paths.extend(env::split_paths(&v))
    }
    env::set_var("PATH", env::join_paths(paths).map_err(|e| e.to_string())?);
    let mut files = vec![];
    plan::files(&o.root, &mut files)?;
    files.sort();
    let mut groups = Vec::new();
    let mut parse_errors = vec![];
    for file in files {
        if !o.prefixes.is_empty()
            && !o
                .prefixes
                .iter()
                .any(|p| p.starts_with(&file) || file.starts_with(p))
        {
            continue;
        }
        match plan::gather(&file, o.synth) {
            Ok(v) => {
                let v = v
                    .into_iter()
                    .filter(|c| selected(c, &o))
                    .collect::<Vec<_>>();
                if !v.is_empty() {
                    groups.push(v)
                }
            }
            Err(e) => parse_errors.push((file, e)),
        }
    }
    let file_count = groups.len();
    for module in ["slang-unit-test-tool", "gfx-unit-test-tool"] {
        for (name, required) in native::units(&o.bin, module)? {
            let c = Case::unit(module, &name, required);
            if selected(&c, &o) {
                groups.push(vec![c])
            }
        }
    }
    let mut seen = HashSet::new();
    for c in groups.iter().flatten() {
        if !seen.insert(c.id.clone()) {
            return Err(format!("duplicate case {}", c.id));
        }
    }
    let mut sink = match &o.events {
        Some(p) => Some(BufWriter::new(
            fs::File::create(p).map_err(|e| e.to_string())?,
        )),
        None => None,
    };
    let (tx, rx) = mpsc::channel::<Value>();
    let record = thread::spawn(move || -> std::io::Result<(usize, usize)> {
        let (mut failed, mut total) = (0, 0);
        for event in rx {
            if let Some(w) = &mut sink {
                serde_json::to_writer(&mut *w, &event)?;
                w.write_all(b"\n")?
            }
            if event["event"] == "final" {
                total += 1;
                let status = event["status"].as_str().unwrap();
                if status == "failed" || status == "gap" {
                    failed += 1
                }
                println!(
                    "{} test: '{}' {}",
                    status,
                    event["case"].as_str().unwrap(),
                    event["reason"]
                        .as_str()
                        .unwrap_or("")
                        .lines()
                        .next()
                        .unwrap_or("")
                )
            }
        }
        if let Some(w) = &mut sink {
            w.flush()?
        }
        Ok((failed, total))
    });
    for (file, e) in &parse_errors {
        tx.send(json!({"event":"discovery_error","file":file,"error":e}))
            .unwrap();
        eprintln!("discovery error {file}: {e}")
    }
    for c in groups.iter().flatten() {
        tx.send(json!({"event":"manifest","case":c.id,"file":c.file,"index":c.index,"command":c.cmd,"target":c.target,"required":c.required,"options":c.opts,"args":c.args,"categories":c.cats,"disabled":c.disabled,"diagnostic":c.diagnostic})).unwrap()
    }
    if o.dry {
        for c in groups.iter().flatten() {
            println!("{}", c.id)
        }
        drop(tx);
        record.join().unwrap().map_err(|e| e.to_string())?;
        return Ok(i32::from(!parse_errors.is_empty()));
    }
    let checker = native::FileCheck::load(&o.bin)?;
    let backends = native::backends(&o.bin)?;
    tx.send(json!({"event":"backend_probe","mask":backends}))
        .unwrap();
    let mut probe = rpc::Server::spawn(&o.bin, true)?;
    let mut mask = 0;
    for (name, bit) in ROUTES {
        if name == "glsl" || o.api & bit == 0 {
            continue;
        }
        let r = probe.call(
            "tool",
            &json!({"toolName":"render-test","args":["-only-startup",format!("-{name}")]}),
            Duration::from_secs(o.timeout),
        )?;
        let code = r["returnCode"].as_i64().unwrap_or(0);
        if code == 0 {
            mask |= bit
        }
        tx.send(json!({"event":"api_probe","name":name,"result":r}))
            .unwrap()
    }
    drop(probe);
    let units = groups.split_off(file_count);
    let gate = (Mutex::new(0usize), std::sync::Condvar::new());
    for phase in [groups, units] {
        let queue = Mutex::new(VecDeque::from(phase));
        thread::scope(|scope| {
            for _ in 0..o.workers {
                let tx = tx.clone();
                let queue = &queue;
                let o = &o;
                let gate = &gate;
                let checker = &checker;
                scope.spawn(move||{let mut worker=runner::Worker{options:o,checker,log:tx.clone(),server:None,mask,backends};let mut batch_count=0;
            loop{let group=queue.lock().unwrap().pop_front();let Some(group)=group else{break};
            for c in group{
                let gpu=c.required & (1|2|4|8|32|64)!=0;
                if gpu{let v=gate.0.lock().unwrap();let mut v=gate.1.wait_while(v,|v|*v>=o.gpu_limit).unwrap();*v+=1}
                let mut status="failed";let mut reason=String::new();
                for attempt in 1..=if o.retry{2}else{1}{
                    let result=worker.run(&c);reason=result.as_ref().err().cloned().unwrap_or_default();
                    status=match result{Ok("ignored") if attempt>1=>{reason="retry ignored a previous failure".into();"failed"},Ok(s)=>s,Err(_) if reason.starts_with("unimplemented")=>"gap",Err(_) if !reason.starts_with("transport")&&o.expected.contains(&c.id)=>"expected-failure",Err(_)=>"failed"};
                    tx.send(json!({"event":"attempt","case":c.id,"attempt":attempt,"status":status,"reason":reason})).unwrap();
                    if status!="failed"||reason.starts_with("transport"){break}
                }
                if gpu{*gate.0.lock().unwrap()-=1;gate.1.notify_one()}
                tx.send(json!({"event":"final","case":c.id,"status":status,"reason":reason})).unwrap();batch_count+=1;
            }if o.batch>0&&batch_count>=o.batch{worker.close("batch boundary");batch_count=0}
            }worker.close("phase complete");});
            }
        });
    }
    drop(tx);
    let (failed, total) = record.join().unwrap().map_err(|e| e.to_string())?;
    println!(
        "{} final records, {} failures or migration gaps, {} discovery errors",
        total,
        failed,
        parse_errors.len()
    );
    Ok(i32::from(failed != 0 || !parse_errors.is_empty()))
}
fn main() {
    match execute() {
        Ok(c) => std::process::exit(c),
        Err(e) => {
            eprintln!("slang-test-rs: {e}");
            std::process::exit(2)
        }
    }
}
