use crate::{check, native::FileCheck, plan::Case, rpc::Server, Options};
use serde_json::{json, Value};
use std::{fs, io::ErrorKind, sync::mpsc::Sender};
pub struct Worker<'a> {
    pub options: &'a Options,
    pub checker: &'a FileCheck,
    pub log: Sender<Value>,
    pub server: Option<Server>,
    pub mask: u32,
    pub backends: u32,
}
fn backend_index(name: &str) -> Option<usize> {
    [
        "none",
        "fxc",
        "dxc",
        "glslang",
        "spirv-dis",
        "clang",
        "visualstudio",
        "gcc",
        "genericcpp",
        "nvrtc",
        "llvm",
        "spirv-opt",
        "metal",
        "tint",
        "spirv-link",
    ]
    .iter()
    .position(|&s| s == name)
}
fn compiler_backend(target: &str) -> Option<&'static str> {
    match target {
        "dxbc" | "dxbc-asm" => Some("fxc"),
        "dxil" | "dxil-asm" => Some("dxc"),
        "metallib" | "metallib-asm" | "metal-lib" | "metal-lib-asm" => Some("metal"),
        "ptx" => Some("nvrtc"),
        "wgsl-spirv" | "wgsl-spirv-asm" => Some("tint"),
        "exe" | "sharedlib" | "host-callable" => Some("genericcpp"),
        _ => None,
    }
}
impl Worker<'_> {
    fn event(&self, v: Value) {
        self.log.send(v).expect("event recorder stopped")
    }
    pub fn close(&mut self, reason: &str) {
        if let Some(s) = self.server.take() {
            let pid = s.pid();
            drop(s);
            self.event(json!({"event":"worker_stop","pid":pid,"reason":reason}))
        }
    }
    fn call(&mut self, c: &Case, method: &str, params: Value) -> Result<Value, String> {
        let mut first_cause = None;
        for transport in 1..=2 {
            if self.server.is_none() {
                match Server::start(&self.options.bin, self.options.trial_worker.as_deref()) {
                    Ok(s) => {
                        self.event(json!({"event":"worker_start","pid":s.pid(),"case":c.id}));
                        self.server = Some(s)
                    }
                    Err(e) => {
                        self.event(json!({"event":"transport_failure","case":c.id,"transport":transport,"error":e}));
                        if transport == 1 {
                            continue;
                        }
                        return Err(format!("transport: {e}"));
                    }
                }
            }
            let s = self.server.as_mut().unwrap();
            let pid = s.pid();
            let ord = s.ordinal + 1;
            let prev = s.previous.clone();
            s.previous = c.id.clone();
            self.log.send(json!({"event":"dispatch","case":c.id,"pid":pid,"ordinal":ord,"previous":prev,"method":method,"params":params,"transport":transport})).expect("event recorder stopped");
            let result = s.call(method, &params, self.options.timeout);
            let termination = if result.is_err() {
                s.termination()
            } else {
                None
            };
            self.event(json!({"event":"rpc","case":c.id,"pid":pid,"ordinal":ord,"previous":prev,"method":method,"params":params,"transport":transport,"error":result.as_ref().err(),"worker_exit":termination,"return_code":result.as_ref().ok().and_then(|r|r["returnCode"].as_i64()).or_else(||result.is_ok().then_some(0))}));
            match result {
                Ok(r) => return Ok(r),
                Err(e) => {
                    self.close(&e);
                    if e.contains("timed out") {
                        return Err(format!("worker timeout: {e}"));
                    }
                    if e.starts_with("worker write:") {
                        return Err(format!("transport: {e}"));
                    }
                    let cause = if e.starts_with("EOF") || e.starts_with("truncated worker frame") {
                        "loss"
                    } else {
                        "protocol error"
                    };
                    if transport == 2 {
                        if first_cause == Some(cause) {
                            return Err(format!("repeated worker {cause}: {e}"));
                        }
                        return Err(format!("transport: {e}"));
                    }
                    first_cause = Some(cause);
                }
            }
        }
        unreachable!()
    }
    fn compiler_call(&mut self, c: &Case, mut args: Vec<String>) -> Result<Value, String> {
        if !args.iter().any(|a| {
            matches!(
                a.as_str(),
                "-O0" | "-O1" | "-O2" | "-O3" | "-Odefault" | "-Ohigh" | "-Onone" | "-Omaximal"
            )
        }) {
            args.insert(0, self.options.opt.clone())
        }
        self.call(c, "tool", json!({"toolName":"slangc","args":args}))
    }
    fn cross(&mut self, c: &Case) -> Result<&'static str, String> {
        let hlsl = c.cmd != "CROSS_COMPILE";
        let pair = if c.cmd == "COMPARE_DXIL" {
            ("dxil-assembly", "dxc")
        } else {
            ("dxbc-assembly", "fxc")
        };
        let target = c
            .args
            .windows(2)
            .find(|a| a[0] == "-target")
            .map(|a| a[1].as_str());
        let backend = if hlsl {
            pair.1
        } else if target.is_some_and(|s| s.starts_with("dxil")) {
            "dxc"
        } else if target.is_some_and(|s| s.starts_with("dxbc")) {
            "fxc"
        } else {
            "glslang"
        };
        if backend_index(backend).is_some_and(|i| self.backends & (1 << i) == 0) {
            return Ok("ignored");
        }
        let mut actual_args = vec![c.file.clone()];
        if !hlsl {
            actual_args.push("-emit-spirv-via-glsl".into())
        }
        actual_args.extend(c.args.clone());
        if hlsl {
            actual_args.extend([
                "-D".into(),
                "__SLANG__".into(),
                "-target".into(),
                pair.0.into(),
            ])
        }
        let mut baseline_args = vec![];
        if hlsl {
            baseline_args.push(c.file.clone());
            baseline_args.extend(c.args.clone());
            baseline_args.extend([
                "-target".into(),
                pair.0.into(),
                "-pass-through".into(),
                backend.into(),
            ]);
        } else {
            if target.is_some() {
                baseline_args.push(format!(
                    "{}.{}",
                    c.file,
                    if backend == "glslang" { "glsl" } else { "hlsl" }
                ));
                if backend == "glslang" {
                    baseline_args.push("-emit-spirv-via-glsl".into())
                }
                baseline_args.extend(["-pass-through".into(), backend.into()]);
            }
            baseline_args.extend(c.args.clone())
        }
        let mut expected = String::new();
        if hlsl {
            let r = self.compiler_call(c, baseline_args.clone())?;
            expected = check::transcript(&r, false);
            fs::write(format!("{}.expected", c.stem), &expected).map_err(|e| e.to_string())?
        }
        let r = self.compiler_call(c, actual_args)?;
        let text = check::transcript(&r, false);
        let code = r["returnCode"].as_i64().unwrap_or(0);
        if code == 4 {
            return Ok("ignored");
        }
        if code != 0 {
            fs::write(format!("{}.actual", c.stem), text).map_err(|e| e.to_string())?;
            return Err(format!("compiler exit {code}"));
        }
        if let Some(p) = c.opts.get("filecheck") {
            self.checker.check(&c.file, p, &text)?
        } else {
            if !hlsl {
                let ref_result = self.compiler_call(c, baseline_args)?;
                expected = check::transcript(&ref_result, false);
                fs::write(format!("{}.expected", c.stem), &expected).map_err(|e| e.to_string())?
            }
            if expected.lines().ne(text.lines()) {
                fs::write(format!("{}.actual", c.stem), text).map_err(|e| e.to_string())?;
                return Err("cross-compiler output differs".into());
            }
        }
        Ok("passed")
    }
    pub fn run(&mut self, c: &Case, prerequisite: bool) -> Result<&'static str, String> {
        if c.disabled
            || c.required != 0 && c.required & self.mask == 0
            || c.required == 0
                && !self.options.compile
                && !prerequisite
                && !c
                    .args
                    .windows(2)
                    .any(|p| p[0] == "-target" && p[1] == "ptx")
        {
            return Ok("ignored");
        }
        if let Some((module, name)) = &c.unit {
            let r=self.call(c,"unitTest",json!({"moduleName":module,"testName":name,"enabledApis":self.mask,"enableDebugLayers":self.options.debug}))?;
            if !r["debugLayer"].as_str().unwrap_or("").is_empty() {
                return Err(check::transcript(&r, false));
            }
            return match r["returnCode"].as_i64().unwrap_or(0) {
                0 => Ok("passed"),
                4 => Ok("ignored"),
                _ => Err(check::transcript(&r, false)),
            };
        }
        if matches!(
            c.cmd.as_str(),
            "CROSS_COMPILE" | "COMPARE_HLSL" | "COMPARE_DXIL"
        ) {
            return self.cross(c);
        }
        let compute = matches!(
            c.cmd.as_str(),
            "COMPARE_COMPUTE" | "COMPARE_COMPUTE_EX" | "HLSL_COMPUTE" | "COMPARE_RENDER_COMPUTE"
        );
        let render = compute || matches!(c.cmd.as_str(), "COMPILE_TARGET" | "PERFORMANCE_PROFILE");
        let mut args = vec![];
        let mut tool = "slangc";
        let mut defaults = Some(check::EMPTY);
        match c.cmd.as_str() {
            "SIMPLE" | "SIMPLE_EX" | "SIMPLE_LINE" | "CPP_COMPILER_COMPILE" | "COMPILE" => {
                if matches!(
                    c.cmd.as_str(),
                    "SIMPLE" | "SIMPLE_LINE" | "CPP_COMPILER_COMPILE"
                ) {
                    args.push(c.file.clone())
                }
                if c.opts.contains_key("diag") {
                    args.push("-enable-machine-readable-diagnostics".into())
                }
                let target = c
                    .args
                    .windows(2)
                    .find(|p| p[0] == "-target")
                    .map_or("", |p| p[1].as_str());
                let backend = c
                    .args
                    .windows(2)
                    .find(|p| p[0] == "-pass-through")
                    .map(|p| p[1].as_str())
                    .or_else(|| compiler_backend(target));
                let absent =
                    |name: &str| backend_index(name).is_some_and(|i| self.backends & (1 << i) == 0);
                if backend.is_some_and(absent) {
                    return Ok("ignored");
                }
                if c.args
                    .iter()
                    .any(|a| a.starts_with("-DNV_SHADER_EXTN_SLOT="))
                    && !self.options.bin.ancestors().any(|p| {
                        p.join("external/nvapi/nvHLSLExtns.h").exists()
                            && (p.join("include/slang-cpp-prelude.h").exists()
                                || p.join("prelude/slang-cpp-prelude.h").exists())
                    })
                {
                    return Ok("ignored");
                }
                let validation = match target {
                    "metal" => Some("metal"),
                    "wgsl" => Some("tint"),
                    "cuda" => Some("nvrtc"),
                    "glsl" => Some("glslang"),
                    "hlsl" => {
                        let sm6 = c.args.windows(2).any(|p| {
                            matches!(p[0].as_str(), "-profile" | "-capability")
                                && p[1].contains("_6_")
                                || p[0] == "-stage"
                                    && matches!(
                                        p[1].as_str(),
                                        "raygeneration"
                                            | "intersection"
                                            | "closesthit"
                                            | "anyhit"
                                            | "miss"
                                            | "callable"
                                    )
                        });
                        Some(if sm6 { "dxc" } else { "fxc" })
                    }
                    _ => None,
                };
                let skip_validation = c.cmd != "COMPILE" && validation.is_some_and(absent);
                args.extend(
                    c.args
                        .iter()
                        .filter(|s| {
                            s.as_str() != "-preserve-embedded-source"
                                && !(skip_validation
                                    && s.as_str() == "-validate-with-downstream-compiler")
                        })
                        .cloned(),
                );
            }
            "REFLECTION" | "CPU_REFLECTION" => {
                tool = "slang-reflection-test";
                args.push(c.file.clone());
                args.extend(c.args.clone());
                defaults = None
            }
            "INTERPRET" => {
                tool = "slangi";
                let mut rest = vec![];
                let mut list = c.args.iter();
                while let Some(arg) = list.next() {
                    match arg.as_str() {
                        "-entry" => {
                            args.push(arg.clone());
                            if let Some(entry) = list.next() {
                                args.push(entry.clone())
                            }
                        }
                        "-disasm" => args.push(arg.clone()),
                        _ => rest.push(arg.clone()),
                    }
                }
                args.push(c.file.clone());
                args.extend(rest)
            }
            _ if render => {
                tool = "render-test";
                args.push(c.file.clone());
                if c.cmd == "PERFORMANCE_PROFILE" {
                    args.push("-performance-profile".into())
                }
                if self.options.cache {
                    args.push("-cache-rhi-device".into())
                }
                if self.options.debug {
                    args.push("-enable-debug-layers".into())
                }
                args.extend(c.args.clone());
                if !c.target.is_empty() {
                    args.extend([
                        "-Xslang".into(),
                        format!("-DSLANG_TEST_{}", c.target.to_uppercase()),
                    ])
                }
                if matches!(c.cmd.as_str(), "COMPARE_COMPUTE" | "COMPARE_RENDER_COMPUTE")
                    && !c.file.ends_with(".slang")
                {
                    args.push("-slang".into())
                }
                match c.cmd.as_str() {
                    "COMPARE_COMPUTE" => args.push("-compute".into()),
                    "HLSL_COMPUTE" => args.extend(["--hlsl-rewrite".into(), "-compute".into()]),
                    "COMPARE_RENDER_COMPUTE" => args.push("-gcompute".into()),
                    "COMPILE_TARGET" => args.push("-compile-only".into()),
                    _ => (),
                }
                if compute {
                    let out = format!("{}.actual.txt", c.stem);
                    match fs::remove_file(&out) {
                        Ok(()) => (),
                        Err(e) if e.kind() == ErrorKind::NotFound => (),
                        Err(e) => return Err(e.to_string()),
                    }
                    args.extend(["-o".into(), out]);
                }
            }
            _ => return Err(format!("unimplemented handler {}", c.cmd)),
        }
        if c.args
            .windows(2)
            .any(|p| p[0] == "-target" && p[1] == "exe")
        {
            return Err("unimplemented host executable replay".into());
        }
        let opt = |s: &String| {
            matches!(
                s.as_str(),
                "-O0" | "-O1" | "-O2" | "-O3" | "-Odefault" | "-Onone" | "-Ohigh" | "-Omaximal"
            )
        };
        if tool != "slangi" && !args.iter().any(opt) {
            if render {
                args.splice(
                    0..0,
                    [
                        "-Xslang".into(),
                        if c.target == "metal" {
                            "-O1".into()
                        } else {
                            self.options.opt.clone()
                        },
                    ],
                );
            } else {
                args.insert(0, self.options.opt.clone())
            }
        }
        let r = self.call(c, "tool", json!({"toolName":tool,"args":args}))?;
        let code = r["returnCode"].as_i64().unwrap_or(0);
        if code == 4 {
            return Ok("ignored");
        }
        let strip = c
            .args
            .windows(2)
            .any(|p| p[0] == "-target" && matches!(p[1].as_str(), "spirv" | "spirv-asm"))
            && !c.args.iter().any(|s| s == "-preserve-embedded-source");
        let text = check::transcript(&r, strip);
        let verdict = if matches!(
            c.cmd.as_str(),
            "COMPILE" | "COMPILE_TARGET" | "CPP_COMPILER_COMPILE"
        ) {
            if c.cmd == "CPP_COMPILER_COMPILE" {
                fs::write(format!("{}.actual", c.stem), &text).map_err(|e| e.to_string())?
            }
            if code == 0 {
                Ok(())
            } else {
                Err(format!("tool exit {code}"))
            }
        } else if c.cmd == "PERFORMANCE_PROFILE" {
            let time = text
                .lines()
                .find_map(|s| {
                    s.strip_prefix("profile-time=")
                        .and_then(|n| n.trim().parse::<f64>().ok())
                })
                .ok_or("missing profile time")?;
            self.event(json!({"event":"profile","case":c.id,"seconds":time}));
            Ok(())
        } else if c.cmd == "SIMPLE_LINE" {
            static LOC: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
            let re = LOC.get_or_init(|| {
                regex::Regex::new(
                    r"(?m)(?:-->\s*[^\r\n]+?:|[^\s\r\n]+\(|\bERROR:\s+[^:\r\n]+:)([0-9]+)(?:[:,)])",
                )
                .unwrap()
            });
            let err = r["stdError"].as_str().unwrap_or("");
            let loc = re.captures(err).ok_or("no diagnostic location")?;
            let line = format!("{}\n", &loc[1]);
            if let Some(p) = c.opts.get("filecheck") {
                self.checker.check(&c.file, p, &line)
            } else if check::reference(c, ".expected")
                .is_some_and(|(_, v)| v.lines().eq(line.lines()))
            {
                Ok(())
            } else {
                Err(format!("first diagnostic line differs: {line}"))
            }
        } else if tool == "slang-reflection-test"
            && code == 0
            && serde_json::from_str::<Value>(r["stdOut"].as_str().unwrap_or("")).is_err()
        {
            Err("invalid reflection JSON".into())
        } else {
            check::output(c, self.checker, &r, &text, defaults).and_then(|_| {
                if compute {
                    check::buffer(c, self.checker)
                } else {
                    Ok(())
                }
            })
        };
        if verdict.is_err() {
            fs::write(format!("{}.actual", c.stem), &text).map_err(|e| e.to_string())?
        }
        verdict.map(|_| "passed")
    }
}
