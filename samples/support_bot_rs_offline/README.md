# support_bot_rs_offline

Build and run the `samples/support_bot_rs` sample **without crates.io, without the cargo cache,
without the network and without a key**. The sample folder is not written to.

    cd samples/support_bot_rs
    python3 ../support_bot_rs_offline/build.py --run -- Where is my order 1234?

`build.py` copies the project to a build folder (default `$TMPDIR/pipelens_rs_offline/<name>`;
`target/` and `Cargo.lock` live there) and runs

    cargo build --offline --config 'patch.crates-io.<crate>.path="<this folder>/crates/<crate>"' …

for every crate the sample names. The resulting `Cargo.lock` has no registry source at all.

| Stand-in | What it has |
|---|---|
| `tokio` + `tokio-macros` | `#[tokio::main]` as a proc macro written with the toolchain's `proc_macro` only (no syn/quote), and a one-thread `block_on`. Features `macros`, `rt`, `rt-multi-thread`, `full` exist and do nothing. |
| `serde_json` | `Value`, indexing, `as_str`, `Display`, and `json!` as a `macro_rules!` (as in the real crate), plus a `DeserializeOwned` trait only `Value` implements. |
| `async-openai` | `Client<OpenAIConfig>`, `chat().create_byot(..)`: the category comes from keywords. |
| `reqwest` | `Client`, `get`/`post`, `header`, `json`, `send`, `error_for_status`, `json()`: `GET …/orders/<id>` gives `{"status": "shipped"}`, `POST …/v1/messages` a fixed reply; anything else is an error. Nothing is sent. |

The sample reads `ANTHROPIC_API_KEY` with `?`, so `--run` sets it to the word `none`; the
stand-ins never read it. Only the API surface the sample uses exists; another project needs more.
