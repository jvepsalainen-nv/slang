mod artifacts;
mod check;
mod native;
mod plan;
mod rpc;
mod runner;
mod scheduling;
use plan::{Case, ROUTES};
use serde_json::{json, Value};
use std::{
    collections::HashSet,
    env, fs,
    io::{BufWriter, Write},
    path::PathBuf,
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};
struct Options {
    bin: PathBuf,
    root: PathBuf,
    events: Option<PathBuf>,
    schedule_order: Option<PathBuf>,
    workers: usize,
    batch: usize,
    gpu_limit: usize,
    cpu_limit: usize,
    timeout: Duration,
    api: u32,
    synth: u32,
    compile: bool,
    cache: bool,
    debug: bool,
    show_adapter: bool,
    skip_images: bool,
    trial_worker: Option<PathBuf>,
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
            schedule_order: None,
            workers: 1,
            batch: 0,
            gpu_limit: usize::MAX,
            cpu_limit: usize::MAX,
            timeout: Duration::ZERO,
            api: 255,
            synth: 255,
            compile: true,
            cache: true,
            debug: false,
            show_adapter: false,
            skip_images: false,
            trial_worker: None,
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
                "--schedule-order" => o.schedule_order = Some(val()?.into()),
                "-server-count" => o.workers = number(val()?)?,
                "--batch-size" => o.batch = number(val()?)?,
                "--gpu-workers" => o.gpu_limit = number(val()?)?,
                "--cpu-workers" => o.cpu_limit = number(val()?)?,
                "--timeout-seconds" => o.timeout = Duration::from_secs(number(val()?)? as u64),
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
                "-show-adapter-info" => o.show_adapter = true,
                "-skip-reference-image-generation" => o.skip_images = true,
                "--trial-worker" => {
                    o.trial_worker = Some(
                        PathBuf::from(val()?)
                            .canonicalize()
                            .map_err(|e| e.to_string())?,
                    )
                }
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
        if o.timeout.is_zero() {
            let debug = o.bin.ancestors().any(|p| {
                p.file_name()
                    .is_some_and(|s| s.eq_ignore_ascii_case("Debug"))
            });
            let default = if debug && (cfg!(target_arch = "arm") || cfg!(target_arch = "aarch64")) {
                600_000
            } else if debug && cfg!(windows) {
                300_000
            } else {
                120_000
            };
            let mut millis = default;
            if let Ok(value) = env::var("SLANG_TEST_RPC_TIMEOUT_MS") {
                match value.parse::<u64>() {
                    Ok(n) if (1..=86_400_000).contains(&n) => millis = n,
                    _ => eprintln!("ignoring invalid SLANG_TEST_RPC_TIMEOUT_MS {value:?}"),
                }
            }
            o.timeout = Duration::from_millis(millis);
        }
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
    let started = Instant::now();
    let o = Options::parse()?;
    let mut paths = vec![o.bin.clone()];
    if let Some(v) = env::var_os("PATH") {
        paths.extend(env::split_paths(&v))
    }
    env::set_var("PATH", env::join_paths(paths).map_err(|e| e.to_string())?);
    let traversal = Instant::now();
    let mut files = vec![];
    plan::files(&o.root, &mut files)?;
    files.sort();
    let directive_parsing = Instant::now();
    if !o.prefixes.is_empty() {
        files.retain(|file| {
            o.prefixes
                .iter()
                .any(|p| p.starts_with(file) || file.starts_with(p))
        });
    }
    let read_files = |paths: &[String]| {
        let mut groups = Vec::new();
        let mut errors = Vec::new();
        for file in paths {
            match plan::gather(file, o.synth) {
                Ok(mut cases) => {
                    cases.retain(|case| selected(case, &o));
                    if !cases.is_empty() {
                        groups.push(cases);
                    }
                }
                Err(error) => errors.push((file.clone(), error)),
            }
        }
        (groups, errors)
    };
    let readers = thread::available_parallelism()
        .map_or(1, |n| n.get())
        .min(o.workers)
        .min(files.len());
    let (mut groups, parse_errors) = if readers <= 1 {
        read_files(&files)
    } else {
        thread::scope(|scope| {
            let handles: Vec<_> = files
                .chunks(files.len().div_ceil(readers))
                .map(|chunk| scope.spawn(move || read_files(chunk)))
                .collect();
            let mut groups = Vec::new();
            let mut errors = Vec::new();
            // Merge contiguous slices in path order, regardless of which reader finishes first.
            for handle in handles {
                let (batch, failures) = handle.join().expect("directive reader panicked");
                groups.extend(batch);
                errors.extend(failures);
            }
            (groups, errors)
        })
    };
    let unit_enumeration = Instant::now();
    let file_count = groups.len();
    for module in ["slang-unit-test-tool", "gfx-unit-test-tool"] {
        for (name, required) in native::units(&o.bin, module)? {
            let c = Case::unit(module, &name, required);
            if selected(&c, &o) {
                groups.push(vec![c])
            }
        }
    }
    let manifest = Instant::now();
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
                w.write_all(b"\n")?;
                if event["event"] == "dispatch" || event["event"] == "final" {
                    w.flush()?
                }
            }
            if event["event"] == "final" {
                total += 1;
                let status = event["status"].as_str().unwrap();
                if matches!(status, "failed" | "gap" | "aborted") {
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
    let backend_detection = Instant::now();
    let checker = native::FileCheck::load(&o.bin)?;
    let backends = native::backends(&o.bin)?;
    tx.send(json!({"event":"backend_probe","mask":backends}))
        .unwrap();
    let api_detection = Instant::now();
    let mut probe = rpc::Server::spawn(&o.bin, true)?;
    let mut mask = 0;
    for (name, bit) in ROUTES {
        if name == "glsl" || o.api & bit == 0 {
            continue;
        }
        let r = probe.call(
            "tool",
            &json!({"toolName":"render-test","args":["-only-startup",format!("-{name}")]}),
            o.timeout,
        )?;
        let code = r["returnCode"].as_i64().unwrap_or(0);
        if code == 0 {
            mask |= bit;
            if o.show_adapter {
                let adapter=probe.call("tool",&json!({"toolName":"render-test","args":[format!("-{name}"),"-show-adapter-info","-only-startup"]}),o.timeout)?;
                println!("{}", adapter["stdOut"].as_str().unwrap_or(""));
                tx.send(json!({"event":"adapter","name":name,"result":adapter}))
                    .unwrap()
            }
        }
        tx.send(json!({"event":"api_probe","name":name,"result":r}))
            .unwrap()
    }
    drop(probe);
    let ordering = Instant::now();
    let mut units = groups.split_off(file_count);
    if let Some(path) = &o.schedule_order {
        let bytes = fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
        let order: Vec<String> =
            serde_json::from_slice(&bytes).map_err(|e| format!("{}: {e}", path.display()))?;
        let mut ranks = std::collections::HashMap::with_capacity(order.len());
        for (rank, key) in order.into_iter().enumerate() {
            if ranks.insert(key, rank).is_some() {
                return Err("duplicate entry in scheduling order".into());
            }
        }
        // Preserve the phase barrier, directive order, and native order among unlisted files.
        for phase in [&mut groups, &mut units] {
            phase.sort_by_key(|group| ranks.get(&group[0].file).copied().unwrap_or(usize::MAX));
        }
    }
    if o.events.is_some() {
        tx.send(json!({"event": "startup", "discovery_readers": readers, "seconds": {
            "options": (traversal - started).as_secs_f64(),
            "walk_and_sort_paths": (directive_parsing - traversal).as_secs_f64(),
            "read_parse_and_select_files": (unit_enumeration - directive_parsing).as_secs_f64(),
            "enumerate_unit_modules": (manifest - unit_enumeration).as_secs_f64(),
            "validate_and_queue_manifest": (backend_detection - manifest).as_secs_f64(),
            "load_checker_and_probe_backends": (api_detection - backend_detection).as_secs_f64(),
            "probe_render_apis": (ordering - api_detection).as_secs_f64(),
            "order_groups": ordering.elapsed().as_secs_f64()
        }}))
        .unwrap();
    }
    scheduling::run(&o, &checker, &tx, mask, backends, groups, units);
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
