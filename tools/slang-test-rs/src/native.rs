use libloading::{library_filename, Library};
use std::ffi::{c_char, c_void, CStr, CString};
use std::path::Path;

type Factory = unsafe extern "C" fn();
extern "C" {
    fn probe_backends(factory: Factory) -> u32;
    fn check_text(
        factory: Factory,
        file: *const c_char,
        prefix: *const c_char,
        output: *const c_char,
        callback: extern "system" fn(*mut c_void, i32, *const c_char),
        ctx: *mut c_void,
    ) -> i32;
    fn list_units(
        factory: Factory,
        callback: extern "C" fn(*mut c_void, *const c_char, u32),
        ctx: *mut c_void,
    ) -> bool;
}
extern "system" fn diagnostic(ctx: *mut c_void, _kind: i32, text: *const c_char) {
    // All callbacks are synchronous and use the owning call's live buffer.
    unsafe {
        (&mut *ctx.cast::<String>()).push_str(&CStr::from_ptr(text).to_string_lossy());
    }
}
fn plugin(dir: &Path, name: &str) -> std::path::PathBuf {
    let file = library_filename(name);
    let local = dir.join(&file);
    if local.is_file() {
        local
    } else {
        dir.join("../lib").join(file)
    }
}
pub fn backends(dir: &Path) -> Result<u32, String> {
    unsafe {
        let lib = Library::new(plugin(dir, "slang-compiler"))
            .or_else(|_| Library::new(plugin(dir, "slang")))
            .map_err(|e| e.to_string())?;
        let f = lib
            .get::<Factory>(b"slang_createGlobalSession\0")
            .map_err(|e| e.to_string())?;
        Ok(probe_backends(*f))
    }
}
pub struct FileCheck {
    lib: Library,
}
impl FileCheck {
    pub fn load(dir: &Path) -> Result<Self, String> {
        unsafe { Library::new(plugin(dir, "slang-llvm")) }
            .map(|lib| Self { lib })
            .map_err(|e| e.to_string())
    }
    pub fn check(&self, file: &str, prefix: &str, text: &str) -> Result<(), String> {
        let c =
            |s: &str| CString::new(s).map_err(|_| "embedded NUL in FileCheck input".to_string());
        let (file, prefix, text) = (c(file)?, c(prefix)?, c(text)?);
        let mut detail = String::new();
        // lib remains loaded through factory, performTest, callbacks, and release.
        let result = unsafe {
            let f = self
                .lib
                .get::<Factory>(b"createLLVMFileCheck_V1\0")
                .map_err(|e| e.to_string())?;
            check_text(
                *f,
                file.as_ptr(),
                prefix.as_ptr(),
                text.as_ptr(),
                diagnostic,
                (&mut detail as *mut String).cast(),
            )
        };
        if result == 1 {
            Ok(())
        } else {
            Err(format!("FileCheck result {result}: {detail}"))
        }
    }
}
pub fn units(dir: &Path, module: &str) -> Result<Vec<(String, u32)>, String> {
    extern "C" fn add(ctx: *mut c_void, name: *const c_char, apis: u32) {
        unsafe {
            (&mut *ctx.cast::<Vec<(String, u32)>>())
                .push((CStr::from_ptr(name).to_string_lossy().into_owned(), apis));
        }
    }
    let mut list = Vec::<(String, u32)>::new();
    unsafe {
        let lib = Library::new(plugin(dir, module)).map_err(|e| e.to_string())?;
        let f = lib
            .get::<Factory>(b"slangUnitTestGetModule\0")
            .map_err(|e| e.to_string())?;
        if !list_units(*f, add, (&mut list as *mut Vec<_>).cast()) {
            return Err(format!("missing registry for {module}"));
        }
    }
    Ok(list)
}
