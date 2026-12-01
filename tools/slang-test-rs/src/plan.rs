use regex::Regex;
use std::{borrow::Cow, collections::BTreeMap, fs, path::Path, sync::OnceLock};
pub const ROUTES: [(&str, u32); 9] = [
    ("llvm", 128),
    ("wgpu", 64),
    ("cuda", 32),
    ("cpu", 16),
    ("metal", 8),
    ("dx11", 4),
    ("dx12", 2),
    ("vk", 1),
    ("glsl", 1),
];
pub fn bits(api: &str) -> Result<u32, String> {
    match api {
        "all" => Ok(255),
        "none" => Ok(0),
        "mtl" => Ok(8),
        "vulkan" => Ok(1),
        "d3d11" => Ok(4),
        "d3d12" => Ok(2),
        "webgpu" => Ok(64),
        s => ROUTES
            .iter()
            .find(|r| r.0 == s)
            .map(|r| r.1)
            .ok_or_else(|| format!("unknown API {s}")),
    }
}
pub fn api_expr(expr: &str) -> Result<u32, String> {
    let mut mask = 0;
    let mut add = true;
    let mut start = 0;
    for (i, c) in expr
        .char_indices()
        .chain(std::iter::once((expr.len(), ',')))
    {
        if matches!(c, '+' | '-' | ',') {
            if i > start {
                let b = bits(&expr[start..i])?;
                if add {
                    mask |= b
                } else {
                    mask &= !b
                }
            }
            add = c != '-';
            start = i + 1;
        }
    }
    Ok(mask)
}
#[derive(Clone, Debug)]
pub struct Case {
    pub file: String,
    pub stem: String,
    pub id: String,
    pub index: usize,
    pub cmd: String,
    pub args: Vec<String>,
    pub opts: BTreeMap<String, String>,
    pub cats: Vec<String>,
    pub target: String,
    pub required: u32,
    pub disabled: bool,
    pub diagnostic: bool,
    pub unit: Option<(String, String)>,
}
impl Case {
    pub fn unit(module: &str, name: &str, required: u32) -> Self {
        let id = format!("{module}/{name}.internal");
        Self {
            file: id.clone(),
            stem: id.clone(),
            id,
            index: 0,
            cmd: "UNIT".into(),
            args: vec![],
            opts: BTreeMap::new(),
            cats: vec!["unit-test".into()],
            target: String::new(),
            required,
            disabled: false,
            diagnostic: false,
            unit: Some((module.into(), name.into())),
        }
    }
    pub fn numbered(&self) -> String {
        if self.index == 0 {
            self.file.clone()
        } else {
            format!("{}.{}", self.file, self.index)
        }
    }
}
fn words(s: &str, unquote: bool) -> Result<Vec<String>, String> {
    let mut result = vec![];
    let mut buf = String::new();
    let mut quote = None;
    let mut started = false;
    let mut escaped = false;
    for c in s.chars() {
        if escaped {
            buf.push(c);
            escaped = false;
            continue;
        }
        if let Some(q) = quote {
            if c == '\\' {
                if !unquote {
                    buf.push(c)
                }
                escaped = true
            } else if q == c {
                if !unquote {
                    buf.push(c)
                }
                quote = None
            } else {
                buf.push(c)
            }
        } else if c == '"' {
            quote = Some(c);
            started = true;
            if !unquote {
                buf.push(c)
            }
        } else if c.is_whitespace() {
            if started {
                result.push(std::mem::take(&mut buf));
                started = false
            }
        } else {
            buf.push(c);
            started = true
        }
    }
    if quote.is_some() {
        return Err(format!("unterminated quote in {s}"));
    }
    if started {
        result.push(buf)
    }
    Ok(result)
}
fn targets(expr: &str) -> Result<Vec<&'static str>, String> {
    if expr == "none" {
        return Ok(vec![]);
    }
    let mut set = std::collections::BTreeSet::new();
    for spec in expr.split('+') {
        if spec == "all" || spec.starts_with("all-") {
            let mut all = ROUTES
                .map(|r| r.0)
                .into_iter()
                .collect::<std::collections::BTreeSet<_>>();
            for name in spec.split('-').skip(1) {
                if !all.remove(name) {
                    return Err(format!("invalid target {name}"));
                }
            }
            set.extend(all)
        } else {
            set.insert(
                ROUTES
                    .iter()
                    .find(|r| r.0 == spec)
                    .ok_or_else(|| format!("invalid target {spec}"))?
                    .0,
            );
        }
    }
    Ok(ROUTES
        .iter()
        .map(|r| r.0)
        .filter(|s| set.contains(s))
        .collect())
}
pub fn gather(file: &str, api: u32) -> Result<Vec<Case>, String> {
    static RE: OnceLock<Regex> = OnceLock::new();
    let re=RE.get_or_init(||Regex::new(r"^(DISABLE_)?(DIAGNOSTIC_TEST|TEST)\s*(?:\(([^)]*)\))?\s*:\s*([A-Z_0-9]+)\s*(?:\(([^)]*)\))?\s*:(.*)$").unwrap());
    let data = fs::read(file).map_err(|e| format!("{file}: {e}"))?;
    let contents = match data.as_slice() {
        [0xff, 0xfe, bytes @ ..] | [0xfe, 0xff, bytes @ ..] => {
            if bytes.len() % 2 != 0 {
                return Err(format!("{file}: incomplete UTF-16 code unit"));
            }
            let little_endian = data[0] == 0xff;
            let words = bytes.chunks_exact(2).map(|pair| {
                let bytes = [pair[0], pair[1]];
                if little_endian {
                    u16::from_le_bytes(bytes)
                } else {
                    u16::from_be_bytes(bytes)
                }
            });
            Cow::Owned(
                char::decode_utf16(words)
                    .map(|ch| ch.unwrap_or(char::REPLACEMENT_CHARACTER))
                    .collect(),
            )
        }
        _ => String::from_utf8_lossy(&data),
    };
    let mut cases = vec![];
    let mut index = 0;
    let mut categories = vec![];
    let dir = file.rsplit_once('/').map_or("", |x| x.0);
    for line in contents.lines() {
        let line = line.trim_start_matches('\u{feff}').trim_start();
        if !line.starts_with("//") {
            continue;
        }
        let d = line.trim_start_matches('/').trim_start();
        if d.starts_with("TEST_IGNORE_FILE") {
            return Ok(vec![]);
        }
        if let Some(cats) = d
            .strip_prefix("TEST_CATEGORY(")
            .and_then(|v| v.split_once(')'))
        {
            categories.extend(cats.0.split(',').map(|s| s.trim().to_owned()));
            continue;
        }
        let Some(m) = re.captures(d) else {
            if ["TEST:", "TEST(", "DIAGNOSTIC_TEST:"]
                .iter()
                .any(|p| d.starts_with(p))
            {
                return Err(format!("unparsed directive: {d}"));
            }
            continue;
        };
        let cmd = m[4].to_owned();
        let mut opts = BTreeMap::new();
        if let Some(options) = m.get(5) {
            for v in options.as_str().split(',') {
                let (k, val) = v.trim().split_once('=').unwrap_or((v.trim(), ""));
                opts.insert(k.trim().to_owned(), val.trim().to_owned());
            }
        }
        let mut args = words(&m[6].replace("$dirname", dir), cmd == "COMPILE")?;
        for i in 1..args.len() {
            if matches!(args[i - 1].as_str(), "-o" | "-separate-debug-info-output") {
                let p = &args[i];
                if p.starts_with(['/', '\\']) || p.as_bytes().get(1) == Some(&b':') {
                    return Err(format!("absolute fixture output {p}"));
                }
                if !p.contains(['/', '\\']) && p != "-" && !dir.is_empty() {
                    args[i] = format!("{dir}/{p}")
                }
            }
        }
        let mut cats = categories.clone();
        if let Some(c) = m.get(3) {
            cats.extend(c.as_str().split(',').map(|s| s.trim().to_owned()))
        }
        let disabled = m.get(1).is_some()
            || cats.iter().any(|cat| match cat.as_str() {
                "metal" | "mtl" => !cfg!(target_os = "macos"),
                "unix" => cfg!(windows),
                "windows" => !cfg!(windows),
                "32-bit" => usize::BITS != 32,
                "64-bit" => usize::BITS != 64,
                _ => false,
            });
        let diagnostic = &m[2] == "DIAGNOSTIC_TEST";
        let base = if index == 0 {
            file.into()
        } else {
            format!("{file}.{index}")
        };
        let mut case = Case {
            file: file.into(),
            stem: base.clone(),
            id: base.clone(),
            index,
            cmd: cmd.clone(),
            args,
            opts,
            cats,
            target: String::new(),
            required: 0,
            disabled,
            diagnostic,
            unit: None,
        };
        index += 1;
        if matches!(
            cmd.as_str(),
            "CPP_COMPILER_COMPILE"
                | "CPP_COMPILER_EXECUTE"
                | "CPP_COMPILER_SHARED_LIBRARY"
                | "EXECUTABLE"
        ) {
            case.required = 16;
            case.id = format!("{base} (cpu)")
        }
        let compute = matches!(
            cmd.as_str(),
            "COMPARE_COMPUTE" | "COMPARE_COMPUTE_EX" | "COMPARE_RENDER_COMPUTE"
        );
        let explicit = case.args.iter().find_map(|s| {
            s.strip_prefix('-')
                .and_then(|s| bits(s).ok())
                .filter(|&b| b.count_ones() == 1)
        });
        if compute && explicit.is_none() {
            if disabled {
                continue;
            }
            for target in targets(case.opts.get("targets").map_or("all", String::as_str))? {
                let b = bits(target)?;
                if b & api == 0 {
                    continue;
                }
                let mut c = case.clone();
                c.target = target.into();
                c.required = b;
                c.id = format!("{base} ({target})");
                c.stem = format!("{base}.{target}");
                c.cats.push(target.into());
                c.args
                    .push(format!("-{}", if target == "glsl" { "vk" } else { target }));
                if b == 1 {
                    c.args.push(
                        if target == "vk" {
                            "-emit-spirv-directly"
                        } else {
                            "-emit-spirv-via-glsl"
                        }
                        .into(),
                    )
                }
                cases.push(c)
            }
        } else {
            if compute || cmd.contains("RENDER") || cmd == "HLSL_COMPUTE" {
                if let Some(b) = explicit {
                    case.required = b;
                    case.id = format!("{base} ({})", ROUTES.iter().find(|r| r.1 == b).unwrap().0)
                }
            }
            cases.push(case)
        }
    }
    // Legacy explicit CPU compute lines also produce a CUDA case if this file has no CUDA route.
    let used = cases.iter().fold(0, |mask, c| mask | c.required);
    if api & 32 != 0 && used & 32 == 0 {
        let expanded = cases.iter().filter(|c| !c.target.is_empty()).count();
        let mut next = index + expanded;
        let mut synthesized = vec![];
        for c in &cases {
            if !matches!(
                c.cmd.as_str(),
                "COMPARE_COMPUTE"
                    | "COMPARE_COMPUTE_EX"
                    | "COMPARE_RENDER_COMPUTE"
                    | "HLSL_COMPUTE"
                    | "PERFORMANCE_PROFILE"
            ) || c.required != 16
                || !c.target.is_empty()
                || c.disabled
                || c.args.windows(2).any(|p| {
                    p[0] == "-source-language" && matches!(p[1].as_str(), "glsl" | "c" | "cpp")
                })
            {
                continue;
            }
            let mut s = c.clone();
            s.index = next;
            next += 1;
            s.stem = s.numbered();
            s.id = format!("{} (cuda)", s.stem);
            s.required = 32;
            s.args.retain(|a| a != "-cpu");
            s.args.push("-cuda".into());
            s.cats.push("cuda".into());
            synthesized.push(s);
        }
        cases.extend(synthesized);
    }
    Ok(cases)
}
pub fn files(root: &Path, entries: &mut Vec<String>) -> Result<(), String> {
    for ent in fs::read_dir(root).map_err(|e| format!("{}: {e}", root.display()))? {
        let ent = ent.map_err(|e| e.to_string())?;
        let p = ent.path();
        let ty = ent.file_type().map_err(|e| e.to_string())?;
        if ty.is_dir() {
            files(&p, entries)?
        } else if ty.is_file() {
            let s = p.to_string_lossy().replace('\\', "/");
            if [
                ".slang.md",
                ".slang",
                ".hlsl",
                ".fx",
                ".glsl",
                ".vert",
                ".frag",
                ".geom",
                ".tesc",
                ".tese",
                ".comp",
                ".internal",
                ".ahit",
                ".chit",
                ".miss",
                ".rgen",
                ".c",
                ".cpp",
                ".cu",
            ]
            .iter()
            .any(|e| s.ends_with(e))
            {
                entries.push(s)
            }
        }
    }
    Ok(())
}
