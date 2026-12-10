# support_bot_rs

The pipelens sample support bot, in Rust. pipelens only reads it; the importer never builds or runs it.

- `cargo run -- "Where is my order 1234?"` handles one ticket on the command line and exits (`src/main.rs`).
- Keys come from the environment: `OPENAI_API_KEY` (classify) and `ANTHROPIC_API_KEY` (reply).

What it shows the importer: a Cargo `[[bin]]` with `#[tokio::main]`, modules in sub-folders
(`src/llm/`, `src/handlers/`), one `impl Bot` with methods, an `async-openai` call, a second LLM call
as a plain `reqwest` POST to a model API host, a `reqwest` order lookup, and one dispatch through
the `Handler` trait that parsing cannot pin down (three options).
