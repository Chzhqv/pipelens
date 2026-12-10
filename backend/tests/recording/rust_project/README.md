A small Rust program the Rust recorder tests build and run (and only this, plus the repo's samples).
Standard library only: no crate is fetched. `fixture <mode> [n]` picks what it does (see src/main.rs).
`build.rs` writes the names of its environment variables to the file named in REC_TEST_BUILD_OUT, if set,
prints REC_TEST_SECRET as a cargo warning (it must come back masked in the build log), and sleeps
REC_TEST_BUILD_SLEEP seconds (for the Stop and build time limit tests).
