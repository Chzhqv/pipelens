use std::env;

fn main() {
    println!("cargo:rerun-if-env-changed=REC_TEST_BUILD_OUT");
    println!("cargo:rerun-if-env-changed=REC_TEST_SECRET");
    println!("cargo:rerun-if-env-changed=REC_TEST_BUILD_SLEEP");
    if let Ok(seconds) = env::var("REC_TEST_BUILD_SLEEP") {
        std::thread::sleep(std::time::Duration::from_secs(seconds.parse().unwrap_or(0)));
    }
    if let Ok(path) = env::var("REC_TEST_BUILD_OUT") {
        let mut names: Vec<String> = env::vars().map(|(name, _)| name).collect();
        names.sort();
        std::fs::write(path, names.join("\n")).unwrap();
    }
    if let Ok(secret) = env::var("REC_TEST_SECRET") {
        println!("cargo:warning=building with {secret}");
    }
}
