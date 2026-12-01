fn main() {
    println!("cargo:rerun-if-changed=src/native.cpp");
    println!("cargo:rerun-if-env-changed=SLANG_EXTERNAL_DIR");
    let ext = std::env::var("SLANG_EXTERNAL_DIR").unwrap_or_else(|_| "../../external".into());
    cc::Build::new()
        .cpp(true)
        .std("c++20")
        .include("../../include")
        .include("../../tools")
        .include("../../source")
        .include(format!("{ext}/unordered_dense/include"))
        .file("src/native.cpp")
        .compile("slang_test_bridge");
}
