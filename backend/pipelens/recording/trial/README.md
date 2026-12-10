# Stage 4 trial prototypes (step T1)

**Prototypes, not the recorder.** Nothing here is wired into the API or tested by pytest. They
were used to fill in the trial report (`plans/stage4-trial-report.md`, outside the repository).

| File | What it is |
|---|---|
| `offsets.py` | `python -m pipelens.recording.trial.offsets <project>`: per file, each parsed function's id, lines and body offsets (open/close brace or expression), plus the file's sha256. Uses the parsed functions, not the pruned FactGraph. |
| `node_hook/record.mjs` | Node 22.15+ load hook (`module.registerHooks`): wraps each function body at the table's offsets, same lines; events as JSON lines. `PIPELENS_TRACE_MODE=als` (default, AsyncLocalStorage depth) or `counter`. |
| `node_hook/inspector_worker.mjs` | Breakpoints at function starts through `Session.connectToMainThread` in a worker: calls only, for comparison. |
| `node_hook/inspector_trial.mjs` | Same-thread inspector session: breakpoints (misses calls during ESM module evaluation), precise coverage, CPU profile. |
| `rust_instrument.py` | `python -m pipelens.recording.trial.rust_instrument <project> <build dir>`: copy, a guard (sync fn) or a `Traced` wrapper (async fn) on the line of the body's `{`, a generated std-only `pipelens_trace` path crate added to the copy's `[dependencies]`. Build the copy, run it with `PIPELENS_TRACE_OUT`. |
| `fixtures/edge_ts`, `fixtures/edge_rs` | Edge cases: classes, expression arrows, generators, overlapping async, CommonJS, a throw / trait defaults, generics, const fn, a macro-made fn, nested fn, panic, a thread, interleaved futures, lib + bin. |

Sample commands (from `samples/support_bot_ts`, Node 22.18+):

    python -m pipelens.recording.trial.offsets . > /tmp/t.json
    PIPELENS_TRACE_TABLE=/tmp/t.json PIPELENS_TRACE_OUT=/tmp/e.jsonl \
      node --import ../../backend/pipelens/recording/trial/node_hook/record.mjs \
           --import ../support_bot_ts_offline/offline.mjs src/cli.ts Where is my order 1234?

Rust (from `samples/support_bot_rs`):

    python -m pipelens.recording.trial.rust_instrument . /tmp/rs_build
    PIPELENS_TRACE_OUT=/tmp/e.jsonl python3 ../support_bot_rs_offline/build.py \
      --project /tmp/rs_build/src_copy --build-dir /tmp/rs_build --no-copy --run -- Where is my order 1234?
