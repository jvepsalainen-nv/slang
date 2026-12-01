use crate::{native::FileCheck, plan::Case};
use serde_json::Value;
use std::{collections::HashSet, fs};
pub const EMPTY: &str = "result code = 0\nstandard error = {\n}\nstandard output = {\n}\n";
pub fn transcript(r: &Value, strip: bool) -> String {
    let code = r["returnCode"].as_i64().unwrap_or(0);
    let get = |key: &str| r[key].as_str().unwrap_or("").replace("\r\n", "\n");
    let mut out = get("stdOut");
    if strip && !out.is_empty() {
        let ids: HashSet<_> = out
            .lines()
            .filter(|l| l.contains(" DebugSource "))
            .filter_map(|l| l.split_whitespace().last())
            .collect();
        let mut skip = false;
        let mut clean = String::new();
        for l in out.lines() {
            if skip {
                if l.trim().ends_with('"') && !l.trim().ends_with("\\\"") {
                    skip = false
                }
                continue;
            }
            if let Some((id, _)) = l.trim().split_once(" = OpString") {
                if ids.contains(id) {
                    skip = true;
                    if let Some((prefix, _)) = l.split_once('"') {
                        clean.push_str(prefix);
                        clean.push_str("\"// slang-test removed the embedded source\n// Use \x60-preserve-embedded-source\x60 to keep it explicitly\n\"\n")
                    }
                    continue;
                }
            }
            clean.push_str(l);
            clean.push('\n')
        }
        out = clean;
    }
    let mut text = format!(
        "result code = {code}\nstandard error = {{\n{}}}\nstandard output = {{\n{out}}}\n",
        get("stdError")
    );
    let debug = get("debugLayer");
    if !debug.is_empty() {
        text += &format!("debug layer = {{\n{debug}}}\n")
    }
    text
}
fn diagnostics(c: &Case, prefix: &str, err: &str) -> Result<(), String> {
    let source = fs::read_to_string(&c.file).map_err(|e| e.to_string())?;
    let mut rows: Vec<Vec<&str>> = vec![];
    for l in err.lines() {
        let row = l.trim_end_matches('\t').splitn(8, '\t').collect::<Vec<_>>();
        if row.len() != 8 || !row[0].starts_with('E') {
            continue;
        }
        if row[1] == "span"
            && rows.iter().any(|r| {
                !matches!(r[1], "span" | "note-span") && r[0] == row[0] && r[2..] == row[2..]
            })
        {
            continue;
        }
        rows.push(row);
    }
    let mut used = vec![false; rows.len()];
    let marker = format!("//{prefix}:");
    let block_start = format!("/*{prefix}:");
    let mut block: Option<bool> = None;
    let mut last = 0;
    for (i, line) in source.lines().enumerate() {
        let l = line.trim();
        if let Some(active) = block {
            if l.starts_with("*/") {
                block = None;
                continue;
            }
            if !active {
                continue;
            }
        } else if l.starts_with(&block_start) {
            block = Some(true);
            continue;
        } else if let Some((head, _)) = l.strip_prefix("/*").and_then(|v| v.split_once(':')) {
            if !head.is_empty() && head.chars().all(|c| c.is_ascii_alphanumeric() || c == '_') {
                block = (!l.contains("*/")).then_some(false);
                continue;
            }
        }
        let content = if block == Some(true) {
            l
        } else if let Some(text) = l.strip_prefix(&marker) {
            text
        } else {
            let annotation = l
                .strip_prefix("//")
                .and_then(|v| v.split_once(':'))
                .is_some_and(|(k, _)| {
                    !k.is_empty() && k.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
                });
            if !l.is_empty() && !annotation {
                last = i + 1
            }
            continue;
        };
        let pos = content
            .find('^')
            .and_then(|_| line.find('^'))
            .map(|i| (i + 1, line[i..].bytes().take_while(|c| *c == b'^').count()));
        let msg = if let Some((col, n)) = pos {
            line[col - 1 + n..].trim()
        } else {
            content.trim()
        };
        if msg.is_empty() {
            continue;
        }
        let found = rows
            .iter()
            .enumerate()
            .position(|(idx, r)| {
                if used[idx] {
                    return false;
                }
                if let Some((col, n)) = pos {
                    let number = |i: usize| r[i].parse::<usize>().unwrap_or(0);
                    if number(3) != last
                        || number(4) != col
                        || !(number(6) == col + n || n == 1 && number(6) == col)
                    {
                        return false;
                    }
                }
                r[7].contains(msg) || format!("{} {}", r[1], r[0]).contains(msg)
            })
            .ok_or_else(|| format!("diagnostic mismatch at {}:{}: {msg}", c.file, i + 1))?;
        used[found] = true;
    }
    if !c.opts.contains_key("non-exhaustive") {
        if let Some(i) = used.iter().position(|u| !*u) {
            return Err(format!("unexpected diagnostic {}", rows[i].join("\t")));
        }
    }
    Ok(())
}
pub fn reference(c: &Case, suffix: &str) -> Option<(String, String)> {
    [c.numbered(), c.file.clone()]
        .into_iter()
        .map(|p| p + suffix)
        .find_map(|p| {
            fs::read_to_string(&p).ok().map(|s| {
                (
                    p,
                    s.replace("\r\n", "\n")
                        .trim_start_matches('\u{feff}')
                        .to_owned(),
                )
            })
        })
}
pub fn output(
    c: &Case,
    checker: &FileCheck,
    r: &Value,
    text: &str,
    default: Option<&str>,
) -> Result<(), String> {
    // These native handlers apply an exit-code gate before matching the transcript.
    let checks_exit = matches!(
        c.cmd.as_str(),
        "SIMPLE" | "SIMPLE_EX" | "REFLECTION" | "CPU_REFLECTION" | "INTERPRET"
    );
    if checks_exit && (c.opts.contains_key("diag") || c.opts.contains_key("filecheck")) {
        let default_code = if c.opts.contains_key("diag") { 2 } else { 0 };
        let expected = match c.opts.get("exit-code") {
            None => default_code,
            Some(v) => v
                .parse::<i64>()
                .ok()
                .filter(|k| (0..=2).contains(k))
                .ok_or("invalid expected exit code")?,
        };
        let code = r["returnCode"].as_i64().unwrap_or(0);
        if code != expected {
            return Err(format!("expected exit {expected}, observed {code}"));
        }
    }
    if let Some(p) = c.opts.get("diag") {
        return diagnostics(c, p, r["stdError"].as_str().unwrap_or(""));
    }
    if let Some(p) = c.opts.get("filecheck") {
        return checker.check(&c.file, p, text);
    }
    let (path, expected) = reference(c, ".expected")
        .or_else(|| default.map(|s| ("built-in".into(), s.into())))
        .ok_or("missing .expected baseline")?;
    if text.lines().ne(expected.lines()) {
        return Err(format!("transcript differs from {path}"));
    }
    Ok(())
}
pub fn buffer(c: &Case, checker: &FileCheck) -> Result<(), String> {
    let actual = fs::read_to_string(format!("{}.actual.txt", c.stem))
        .map_err(|e| format!("readback: {e}"))?;
    if let Some(p) = c.opts.get("filecheck-buffer") {
        return checker.check(&c.file, p, &actual);
    }
    let (path, gold) = reference(c, ".expected.txt").ok_or("missing .expected.txt baseline")?;
    let expected = gold.trim_end_matches(['\r', '\n']);
    let mut rows = actual.trim_end_matches(['\r', '\n']).lines();
    let mut floating = false;
    for (idx, want) in expected.lines().enumerate() {
        let got = rows
            .next()
            .ok_or_else(|| format!("short readback at row {}", idx + 1))?;
        let same = if let Some(t) = got.strip_prefix("type:") {
            floating = matches!(
                t.trim(),
                "half"
                    | "float"
                    | "double"
                    | "float16"
                    | "float32"
                    | "float64"
                    | "bfloat16"
                    | "float8_e4m3"
                    | "float8_e5m2"
            );
            got == want
        } else if floating {
            let a = got.trim().parse::<f64>();
            let b = want.trim().parse::<f64>();
            match (a, b) {
                (Ok(a), Ok(b)) => {
                    let sum = a.abs() + b.abs();
                    a == b
                        || (a - b).abs()
                            < 0.0001
                                * if a == 0. || b == 0. || sum < f64::MIN_POSITIVE {
                                    f64::MIN_POSITIVE
                                } else {
                                    sum
                                }
                }
                _ => false,
            }
        } else {
            got.trim() == want.trim()
        };
        if !same {
            return Err(format!(
                "{path} row {} expected {want:?}, got {got:?}",
                idx + 1
            ));
        }
    }
    Ok(())
}
