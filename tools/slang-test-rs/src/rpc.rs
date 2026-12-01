use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::Path;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::time::Duration;

fn frame(r: &mut impl BufRead) -> Result<Value, String> {
    let mut length = None;
    let mut consumed = 0;
    loop {
        let mut line = String::new();
        let size = r
            .take(8193)
            .read_line(&mut line)
            .map_err(|e| e.to_string())?;
        consumed += size;
        if size == 0 {
            return Err("EOF while reading worker header".into());
        }
        if consumed > 8192 {
            return Err("oversized worker header".into());
        }
        if line.trim_end().is_empty() {
            break;
        }
        let (key, value) = line.trim_end().split_once(':').ok_or_else(|| {
            format!(
                "malformed worker header {:?}",
                line.chars().take(128).collect::<String>()
            )
        })?;
        if key.eq_ignore_ascii_case("Content-Length") {
            if length.is_some() {
                return Err("duplicate Content-Length".into());
            }
            length = Some(
                value
                    .trim()
                    .parse::<usize>()
                    .map_err(|_| "invalid Content-Length")?,
            );
        }
    }
    let n = length
        .filter(|&n| n <= 256 * 1024 * 1024)
        .ok_or("missing or oversized Content-Length")?;
    let mut body = vec![0; n];
    r.read_exact(&mut body)
        .map_err(|e| format!("truncated worker frame: {e}"))?;
    serde_json::from_slice(&body).map_err(|e| {
        format!(
            "malformed JSON: {e}, sample {:?}",
            String::from_utf8_lossy(&body[..n.min(128)])
        )
    })
}
pub struct Server {
    child: Child,
    #[cfg(windows)]
    job: Option<std::os::windows::io::OwnedHandle>,
    input: ChildStdin,
    replies: Receiver<Result<Value, String>>,
    pub ordinal: u64,
    pub previous: String,
}
impl Server {
    pub fn start(dir: &Path, replacement: Option<&Path>) -> Result<Self, String> {
        Self::launch(dir, false, replacement)
    }
    pub fn spawn(dir: &Path, probe: bool) -> Result<Self, String> {
        Self::launch(dir, probe, None)
    }
    fn launch(dir: &Path, probe: bool, replacement: Option<&Path>) -> Result<Self, String> {
        let default_path = dir.join(format!("test-server{}", std::env::consts::EXE_SUFFIX));
        let mut cmd = Command::new(replacement.unwrap_or(&default_path));
        #[cfg(unix)]
        {
            use std::os::unix::process::CommandExt;
            cmd.process_group(0);
        }
        if probe {
            for name in ["DIE", "GARBLE", "KILL"] {
                cmd.env_remove(format!("SLANG_TEST_SERVER_{name}_ON_REQUEST"));
            }
        }
        let mut child = cmd
            .args(["-parent-pid", &std::process::id().to_string()])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit())
            .spawn()
            .map_err(|e| format!("worker start: {e}"))?;
        #[cfg(windows)]
        let job = {
            use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle, RawHandle};
            extern "C" {
                fn own_worker_tree(process: RawHandle) -> RawHandle;
            }
            let job = unsafe { own_worker_tree(child.as_raw_handle()) };
            if job.is_null() {
                let e = std::io::Error::last_os_error();
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("worker containment: {e}"));
            }
            Some(unsafe { OwnedHandle::from_raw_handle(job) })
        };
        let input = child.stdin.take().unwrap();
        let mut reader = BufReader::new(child.stdout.take().unwrap());
        let (tx, replies) = mpsc::channel();
        std::thread::spawn(move || loop {
            let reply = frame(&mut reader);
            let failed = reply.is_err();
            if tx.send(reply).is_err() || failed {
                break;
            }
        });
        Ok(Self {
            child,
            #[cfg(windows)]
            job,
            input,
            replies,
            ordinal: 0,
            previous: String::new(),
        })
    }
    pub fn termination(&mut self) -> Option<String> {
        self.child
            .try_wait()
            .ok()
            .flatten()
            .map(|status| status.to_string())
    }
    pub fn pid(&self) -> u32 {
        self.child.id()
    }
    pub fn call(
        &mut self,
        method: &str,
        params: &Value,
        timeout: Duration,
    ) -> Result<Value, String> {
        self.ordinal += 1;
        let id = self.ordinal;
        let body =
            serde_json::to_vec(&json!({"jsonrpc":"2.0","id":id,"method":method,"params":params}))
                .unwrap();
        let mut packet = format!("Content-Length: {}\r\n\r\n", body.len()).into_bytes();
        packet.extend(body);
        self.input
            .write_all(&packet)
            .and_then(|_| self.input.flush())
            .map_err(|e| format!("worker write: {e}"))?;
        let response = self
            .replies
            .recv_timeout(timeout)
            .map_err(|e| format!("reply {e}"))??;
        if response["id"].as_u64() != Some(id) || !response["result"].is_object() {
            return Err(format!(
                "invalid response: {}",
                response.to_string().chars().take(256).collect::<String>()
            ));
        }
        let result = &response["result"];
        for key in ["returnCode", "result"] {
            if result.get(key).is_some_and(|v| !v.is_i64()) {
                return Err(format!("invalid worker {key}"));
            }
        }
        for key in ["stdOut", "stdError", "debugLayer"] {
            if result.get(key).is_some_and(|v| !v.is_string()) {
                return Err(format!("invalid worker {key}"));
            }
        }
        Ok(result.clone())
    }
}
impl Drop for Server {
    fn drop(&mut self) {
        #[cfg(windows)]
        drop(self.job.take());
        #[cfg(unix)]
        {
            extern "C" {
                fn kill(pid: i32, signal: i32) -> i32;
            }
            unsafe {
                kill(-(self.child.id() as i32), 9);
            }
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
