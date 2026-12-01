use crate::{check,native::FileCheck,plan::Case,rpc::Server,Options};
use serde_json::{json,Value};
use std::{fs,io::ErrorKind,sync::mpsc::Sender,time::Duration};
pub struct Worker<'a>{pub options:&'a Options,pub checker:&'a FileCheck,pub log:Sender<Value>,pub server:Option<Server>,pub mask:u32}
impl Worker<'_>{
    fn event(&self,v:Value){self.log.send(v).expect("event recorder stopped")}
    pub fn close(&mut self,reason:&str){if let Some(s)=self.server.take(){let pid=s.pid();drop(s);self.event(json!({"event":"worker_stop","pid":pid,"reason":reason}))}}
    fn call(&mut self,c:&Case,method:&str,params:Value)->Result<Value,String>{
        for transport in 1..=2{
            if self.server.is_none(){match Server::start(&self.options.bin){
                Ok(s)=>{self.event(json!({"event":"worker_start","pid":s.pid(),"case":c.id}));self.server=Some(s)}
                Err(e)=>{self.event(json!({"event":"transport_failure","case":c.id,"transport":transport,"error":e}));if transport==1{continue}return Err(e)}
            }}
            let s=self.server.as_mut().unwrap();
            let pid=s.pid();let ord=s.ordinal+1;let prev=s.previous.clone();s.previous=c.id.clone();
            let result=s.call(method,&params,Duration::from_secs(self.options.timeout));
            self.event(json!({"event":"rpc","case":c.id,"pid":pid,"ordinal":ord,"previous":prev,"method":method,"params":params,"transport":transport,"error":result.as_ref().err(),"return_code":result.as_ref().ok().and_then(|r|r["returnCode"].as_i64()).or_else(||result.is_ok().then_some(0))}));
            match result{Ok(r)=>return Ok(r),Err(e)=>{self.close(&e);if transport==2||e.contains("timed out"){return Err(format!("transport: {e}"))}}}
        }unreachable!()
    }
    pub fn run(&mut self,c:&Case)->Result<&'static str,String>{
        if c.disabled||c.required!=0&&c.required&self.mask==0||c.required==0&&!self.options.compile{return Ok("ignored")}
        if let Some((module,name))=&c.unit{
            let r=self.call(c,"unitTest",json!({"moduleName":module,"testName":name,"enabledApis":self.mask,"enableDebugLayers":self.options.debug}))?;
            if !r["debugLayer"].as_str().unwrap_or("").is_empty(){return Err(check::transcript(&r,false))}
            return match r["returnCode"].as_i64().unwrap_or(0){0=>Ok("passed"),4=>Ok("ignored"),_=>Err(check::transcript(&r,false))}
        }
        let compute=matches!(c.cmd.as_str(),"COMPARE_COMPUTE"|"COMPARE_COMPUTE_EX"|"HLSL_COMPUTE"|"COMPARE_RENDER_COMPUTE");
        let render=compute||c.cmd=="COMPILE_TARGET";
        let mut args=vec![];let mut tool="slangc";let mut defaults=Some(check::EMPTY);
        match c.cmd.as_str(){
            "SIMPLE"|"SIMPLE_EX"|"COMPILE"=>{
                if c.cmd=="SIMPLE"{args.push(c.file.clone())}
                if c.opts.contains_key("diag"){args.push("-enable-machine-readable-diagnostics".into())}
                let skip_metal=!cfg!(target_os="macos")&&c.args.windows(2).any(|p|p[0]=="-target"&&matches!(p[1].as_str(),"metal"|"metal-lib"|"metal-lib-asm"));
                args.extend(c.args.iter().filter(|s|s.as_str()!="-preserve-embedded-source"&&!(skip_metal&&s.as_str()=="-validate-with-downstream-compiler")).cloned());
            }
            "REFLECTION"|"CPU_REFLECTION"=>{tool="slang-reflection-test";args.push(c.file.clone());args.extend(c.args.clone());defaults=None}
            "INTERPRET"=>{tool="slangi";let mut rest=vec![];let mut list=c.args.iter();while let Some(arg)=list.next(){match arg.as_str(){"-entry"=>{args.push(arg.clone());if let Some(entry)=list.next(){args.push(entry.clone())}},"-disasm"=>args.push(arg.clone()),_=>rest.push(arg.clone())}}args.push(c.file.clone());args.extend(rest)}
            _ if render=>{
                tool="render-test";args.push(c.file.clone());if self.options.cache{args.push("-cache-rhi-device".into())}if self.options.debug{args.push("-enable-debug-layers".into())}
                args.extend(c.args.clone());if !c.target.is_empty(){args.extend(["-Xslang".into(),format!("-DSLANG_TEST_{}",c.target.to_uppercase())])}
                if matches!(c.cmd.as_str(),"COMPARE_COMPUTE"|"COMPARE_RENDER_COMPUTE")&&!c.file.ends_with(".slang"){args.push("-slang".into())}
                match c.cmd.as_str(){"COMPARE_COMPUTE"=>args.push("-compute".into()),"HLSL_COMPUTE"=>args.extend(["--hlsl-rewrite".into(),"-compute".into()]),"COMPARE_RENDER_COMPUTE"=>args.push("-gcompute".into()),"COMPILE_TARGET"=>args.push("-compile-only".into()),_=>()}
                if compute{let out=format!("{}.actual.txt",c.stem);
                    match fs::remove_file(&out){Ok(())=>(),Err(e) if e.kind()==ErrorKind::NotFound=>(),Err(e)=>return Err(e.to_string())}
                    args.extend(["-o".into(),out]);}
            }
            _=>return Err(format!("unimplemented handler {}",c.cmd))
        }
        if c.args.windows(2).any(|p|p[0]=="-target"&&p[1]=="exe"){return Err("unimplemented host executable replay".into())}
        let opt=|s:&String|matches!(s.as_str(),"-O0"|"-O1"|"-O2"|"-O3"|"-Odefault"|"-Onone"|"-Ohigh"|"-Omaximal");
        if tool!="slangi"&&!args.iter().any(opt){if render{args.splice(0..0,["-Xslang".into(),if c.target=="metal"{"-O1".into()}else{self.options.opt.clone()}]);}else{args.insert(0,self.options.opt.clone())}}
        let r=self.call(c,"tool",json!({"toolName":tool,"args":args}))?;
        let code=r["returnCode"].as_i64().unwrap_or(0);if code==4{return Ok("ignored")}
        let strip=c.args.windows(2).any(|p|p[0]=="-target"&&matches!(p[1].as_str(),"spirv"|"spirv-asm"))&&!c.args.iter().any(|s|s=="-preserve-embedded-source");
        let text=check::transcript(&r,strip);
        let verdict=if matches!(c.cmd.as_str(),"COMPILE"|"COMPILE_TARGET"){if code==0{Ok(())}else{Err(format!("tool exit {code}"))}}
        else if tool=="slang-reflection-test"&&code==0&&serde_json::from_str::<Value>(r["stdOut"].as_str().unwrap_or("")).is_err(){Err("invalid reflection JSON".into())}
        else{check::output(c,self.checker,&r,&text,defaults).and_then(|_|if compute{check::buffer(c,self.checker)}else{Ok(())})};
        if verdict.is_err(){fs::write(format!("{}.actual",c.stem),&text).map_err(|e|e.to_string())?}
        verdict.map(|_|"passed")
    }
}
