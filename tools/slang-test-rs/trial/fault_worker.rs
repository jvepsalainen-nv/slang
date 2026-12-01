//! Disposable protocol peer for faults not available in the production test-server.
use std::{env,fs,io::{self,BufRead,Read,Write},process::{Command,Stdio},thread,time::Duration};
fn main(){
    if env::args().nth(1).as_deref()==Some("--owned-child"){thread::sleep(Duration::from_secs(90));return}
    let mode=env::var("SLANG_TRIAL_FAULT").unwrap();
    let mut input=io::stdin().lock();
    for ordinal in 1u32..{
        let mut size=None;
        loop{
            let mut line=String::new();
            if input.read_line(&mut line).unwrap()==0{return}
            if line.trim().is_empty(){break}
            if let Some(n)=line.strip_prefix("Content-Length: "){size=Some(n.trim().parse::<usize>().unwrap())}
        }
        let mut request=vec![0;size.unwrap()];input.read_exact(&mut request).unwrap();
        match mode.as_str(){
            "truncated"=>{print!("Content-Length: 100\r\n\r\n{{");return}
            "hang"|"cancel"=>{
                let child=Command::new(env::current_exe().unwrap()).arg("--owned-child")
                    .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap();
                fs::write(env::var("SLANG_TRIAL_PID").unwrap(),format!("{} {}",std::process::id(),child.id())).unwrap();
                thread::sleep(Duration::from_secs(90));return
            }
            "oom"=>{
                fs::write(env::var("SLANG_TRIAL_PID").unwrap(),std::process::id().to_string()).unwrap();
                let mut blocks=Vec::new();
                // Only enabled inside the controller's explicitly size-limited disposable cgroup.
                let cap=env::var("SLANG_TRIAL_MEMORY_CGROUP").expect("owned cgroup required");
                assert_eq!(fs::read_to_string(format!("{cap}/memory.max")).unwrap().trim(),"100663296");
                let attached=||fs::read_to_string(format!("{cap}/cgroup.procs")).unwrap().lines().any(|id|id==std::process::id().to_string());
                let deadline=std::time::Instant::now()+Duration::from_secs(5);
                while !attached() && std::time::Instant::now()<deadline {thread::sleep(Duration::from_millis(20))}
                assert!(attached());
                loop{let mut b=vec![0u8;1024*1024];for i in (0..b.len()).step_by(4096){b[i]=1}blocks.push(b);std::hint::black_box(&blocks);}
            }
            _=>{}
        }
        let id=if mode=="wrong-id"{ordinal+1}else{ordinal};
        let result=format!("{{\"jsonrpc\":\"2.0\",\"id\":{id},\"result\":{{\"returnCode\":0}}}}");
        print!("Content-Length: {}\r\n\r\n{}",result.len(),result);io::stdout().flush().unwrap();
    }
}
