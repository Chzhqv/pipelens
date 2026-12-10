# pipelens

pipelens is a local web app for LLM pipelines. It has two halves that share one flow format:

- **Builder**: put nodes on a canvas, connect them, run the pipeline and watch each node as it runs.
- **Importer**: point it at a Python, TypeScript, JavaScript or Rust project (a folder or a git URL) and get a read-only map of
  who calls whom, with the LLM and HTTP calls marked. Chosen steps can be turned into a pipeline
  ("Make runnable").

It is made for one person on their own machine. There are no accounts.

Read [Safety](#safety) before you run code from a project you do not know.

## What you need

- Linux or macOS
- Python 3.13 or newer (check with `python3 --version`; if it is older, use `python3.13` in the
  setup below)
- Node.js 22.22.2+, 24.15+ or 26+, with npm
- git (for the setup below and for importing git URLs)
- [Claude Code](https://code.claude.com), logged in with your Claude plan (run `claude`, then
  `/login`), to run LLM nodes. Without it you can still build, import and run flows that have no
  LLM node.
- Optional: an [OpenRouter](https://openrouter.ai) API key, if you want pipelens to call models
  through OpenRouter instead (see [The LLM provider](#the-llm-provider)).

## Setup

From the repository root:

```sh
python3 -m venv .venv
.venv/bin/pip install -e "backend[dev]"
cd frontend && npm install && cd ..
```

## The LLM provider

pipelens runs LLM calls with one provider for the whole server. Set `PIPELENS_LLM_PROVIDER` in
the environment or in the `.env` file at the repository root. Restart the backend after you
change it.

- `claude_code` (the default): pipelens starts your local Claude Code (`claude -p`) for each
  call. The calls use your Claude plan login. If `claude` is not on your `PATH`, set
  `PIPELENS_CLAUDE_BIN` to its full path.
- `openrouter`: pipelens calls models through OpenRouter. This needs an API key.

### Claude Code

- Runs share the plan limits with your own Claude Code sessions. When the limit is reached, LLM
  nodes fail with a clear message until it resets.
- pipelens never reads, stores or passes on your login. It only starts `claude`.
- pipelens only uses the plan login. If Claude Code is not logged in, or would use an API key,
  the call fails and says so. pipelens removes `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN`
  from what it passes to `claude`, so a run never bills a key.
- Each call runs with no tools, no MCP servers, no skills and no saved session, in an empty
  temporary folder. At most 4 calls run at the same time.

What is different with Claude Code:

| Setting | With Claude Code |
| --- | --- |
| `temperature` | Ignored. The run log says so if you changed it. |
| `max_tokens` | Ignored. The run log says so if you set it. |
| `json_mode` | The model is told to answer with JSON only, and the answer must parse as JSON. |
| Model names | `haiku`, `sonnet`, `opus`, `fable` or a `claude-...` name. Older `openrouter/anthropic/...` names still work. Other models fail. |
| Chat history | A prompt with several user and assistant messages is sent as one labelled transcript. |
| Cost | An estimate from Claude Code. The call is covered by your plan. The cost cap uses the estimate. |

### OpenRouter

The variable is called `OPENROUTER_API_KEY`. A bare `claude-...` model name is sent as its
`openrouter/anthropic/...` name.

> **TODO: where to put the key is not decided yet.** This section will say where it lives.

Never commit the key or paste it into a flow. Restart the backend after you change it.

## Run

pipelens has two servers. Use two terminals, both starting in the repository root.

Terminal 1, the backend (start this one first):

```sh
.venv/bin/uvicorn pipelens.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Terminal 2, the user interface:

```sh
cd frontend && npm run dev
```

Open <http://localhost:5173>. The top bar should say **backend ok**.

On its first start the backend makes the `data/` folder: the database, cloned repositories and a
secret token in `data/token`. The frontend server adds that token to every request for you.

### If port 8000 or 5173 is busy

All three settings below are needed together. This example uses 8010 and 5180:

```sh
# terminal 1
PIPELENS_UI_ORIGINS=http://localhost:5180,http://127.0.0.1:5180 \
  .venv/bin/uvicorn pipelens.main:app --app-dir backend --host 127.0.0.1 --port 8010

# terminal 2
cd frontend && PIPELENS_BACKEND=http://127.0.0.1:8010 npm run dev -- --port 5180
```

- `PIPELENS_BACKEND` tells the frontend server where the backend is.
- `PIPELENS_UI_ORIGINS` tells the backend which web page may talk to it. Without it, saving and
  running fail with "Origin not allowed".

## A 5-minute tour

### 1. Build a question-and-answer pipeline

1. Click **New**.
2. In the palette on the left, click (or drag) **Input**, **Prompt**, **LLM** and **Output**.
   Click **Auto layout** to line them up.
3. Connect them by dragging from a dot on the right side of a node to a dot on the left side of
   the next one:
   - Input `question` → Prompt `question`
   - Prompt `prompt` → LLM `prompt`
   - LLM `text` → Output `answer`
4. Click the Prompt node. In **System message** on the right, type
   `You answer in one short sentence.`
5. Click **Save**.

The same flow is ready-made in `samples/flows/qa_simple.json`.

### 2. Run it

Click **Run**, type a question and click **Start**. The nodes light up one after another, the
model's text streams in, and the answer appears on the right. This step needs the
[LLM provider](#the-llm-provider).
**Stop** cancels a run.

### 3. Import the sample project

1. Click **Import**, keep **Folder on this machine**, and type the full path of
   `samples/support_bot` (run `pwd` in the repository root to find the first part).
2. Click **Import**. A map appears with a yellow "best guess" banner.
3. Click a step to see its source code on the right. Arrows mean "calls". A map cannot be edited
   or run.

With a working LLM provider the steps get readable names such as "Classify the ticket" (the exact names
vary). Without one, each step is one function, named after it.

**Optional: a TypeScript project.** Import `samples/support_bot_ts` the same way: the same bot in
TypeScript (an Express route, a command-line entry, openai, the AI SDK and `fetch`). Each step has a
small language badge, and a step whose calls parsing could not follow says so ("4 calls could not
be traced"). The walkthrough works the same; **Record a run** is offered for Python only.
`samples/mixed_app` has Python and TypeScript in one folder and gives one map with both.
`samples/support_bot_rs` is the same bot in Rust (a Cargo binary, async-openai, a plain `reqwest` call to a model API, a trait dispatch with three options); pipelens never builds it.

### 4. Walk through it

1. On the map, click **Walkthrough**. A bar opens under the banner.
2. In **Start at**, pick `main`. Entry points come first; any other function works too.
3. Click **Play**. A dot travels from step to step in the order the code would call them, the
   active step lights up, and the right side shows the calling line and one sentence about it.
   **Back** and **Next** (or ← and →) step, Space plays and pauses, the slider jumps, and clicking a
   step jumps to the first stop in it. **Follow** keeps the active step in view. Close or Esc ends it.

The walkthrough is a **guess** from reading the code: nothing is run. It shows every call in a
function in line order, both sides of an `if` and a loop once. A call that can reach several
functions (like the handler picked in `route`) shows each of them, marked "1 of 3" and so on.

### 5. Record a run

The walkthrough above is a guess. A recording shows what really happened in one run.

1. On the map, click **Record a run**.
2. In **Command**, type the command you would use to start the project, run from its folder. For
   the sample:

   ```
   python ../support_bot_offline/run.py Where is my order 1234?
   ```

   `samples/support_bot_offline/` holds tiny stand-ins for `openai`, `anthropic` and `requests`,
   so this runs without a key and without the network. The command is split into words; no shell
   is used, so pipes and `&&` do not work. pipelens remembers the last command for each import.
3. Read the warning: **this runs the project's own code on your computer, with your rights and
   without a sandbox.** Tick the box, then click **Start**. **Stop** ends it early and keeps what
   was recorded; the time limit (60 s unless you change it) does the same.
4. When it ends, click **Play it**. The bar says **Recorded run** (in green) instead of **Guess**,
   and each stop shows how long the call took and how many times in a row it happened.

While a recording is open, the map shows which arrows the run used (solid, with how many calls
went over them), which it did not use (faded), and calls the map missed (dashed purple arrows; all
missed calls, including ones to functions with no box, are listed under **Calls the map missed**).
None of this is saved into the map. **Close** removes it. **Show:** in the bar switches between the
guess and every saved recording.

Only functions in the project's own files are recorded. **Store short previews of values** is off
by default; then no argument or return value is stored. **Environment variables to pass** takes
names only: the run gets their values, and pipelens never stores them; the run sees no other
variables of yours except a few basic ones such as `PATH` and `HOME`.

Recordings are stored in `data/recordings/`. Delete one with **Delete** next to it under **Show:**.

### 6. Make two steps runnable

1. Select the step that holds `classify_ticket`, then Ctrl-click (⌘-click on a Mac) the step that
   holds `build_reply`. The source panel shows which functions a step holds.
2. Click **Make runnable**, then **Create flow**.

You get a **new** pipeline. The map stays in the **Open…** list, unchanged. Each LLM call became a
Prompt node and an LLM node. The LLM nodes use pipelens' default model; each node's **Notes** say
which model the code used.

### 7. Wire it and run it

Nothing is connected between the steps: reading code cannot tell which value goes where. Click
**Auto layout** if the nodes are crowded. There are two Prompt and LLM pairs; tell them apart by
the Prompt's inputs, because which pair comes first can vary:

- the **classify** pair: its Prompt has one input, `text`
- the **answer** pair: its Prompt has two inputs, `question` and `context`

Connect:

- Input `input` → classify Prompt `text`
- Input `input` → answer Prompt `question`
- classify LLM `text` → answer Prompt `context`
- answer LLM `text` → Output `result`

Click **Run**, type `Where is my order 1234?` and click **Start**.

This pipeline only holds the two model calls. The FAQ search that `build_reply` does in the real
code is not part of it (the node's Notes say so), so the answer does not use the FAQ.

## More things to try

- `samples/flows/` holds more example flows. The backend lists them at `GET /api/examples`.
- `rag_with_condition.json` searches a document collection called `faq`. Upload it once, with the
  backend running (change `8000` if your backend uses another port):

  ```sh
  curl -X PUT http://127.0.0.1:8000/api/collections/faq \
    -H "X-Pipelens-Token: $(cat data/token)" -H 'content-type: application/json' \
    -d @samples/collections/faq.json
  ```

- Use the importer from the command line:

  ```sh
  .venv/bin/python -m pipelens.importer.cli samples/support_bot --facts          # what parsing found
  .venv/bin/python -m pipelens.importer.cli samples/support_bot --flow           # the map
  .venv/bin/python -m pipelens.importer.cli samples/support_bot --flow --no-llm  # without a model
  ```

## Safety

- **There is no sandbox.** Code nodes, including the ones made by "Make runnable", run Python on
  your machine with your rights. They can read and change files and use the network. Only run
  code you trust.
- **Environment variables:** a code node gets a minimal environment (such as `PATH` and `HOME`)
  plus only the variables listed in its **Environment variables it may read** setting. So it does not see your API keys unless
  you list them. This does not stop code from reading files on disk, including files that hold
  keys.
- **Importing only reads code.** The importer parses files; it never imports or runs them.
- **Record a run runs the project.** It asks each time, with no sandbox, and passes only the
  environment variables you name. Recordings stay in `data/recordings/`.
- **What is sent to the model during an import:** function names, parameter names, docstrings,
  which function calls which, and the names of the models the code calls. Source code is sent only
  if you tick **Include code snippets**.
- **The map is a best guess.** Code can call things in ways parsing cannot see (dynamic calls,
  reflection, macros), so some calls may be missing or wrong. Dashed arrows are uncertain.
- **Cost:** a run stops when its LLM cost passes $0.50 (with Claude Code: its cost estimate). The limit is `settings.cost_cap_usd` in the
  flow file.
- The backend listens only on `127.0.0.1`, and checks a token and where each request comes from,
  so other web pages cannot use it. Do not make it listen on other addresses.

## What the importer can and cannot see

- It reads Python (`.py`), TypeScript (`.ts`, `.tsx`), JavaScript (`.js`, `.jsx`, `.mjs`, `.cjs`) and Rust (`.rs`):
  up to 2,000 source files and 20 MB in total. For a bigger project, import a sub-folder.
- It skips tests (`tests/`, `__tests__/`, `*.test.*`, `*.spec.*`), tool and build folders (`.venv`,
  `node_modules`, `build`, `dist`, `out`, `.next`, `.nuxt`, `.svelte-kit`, `coverage`, `.turbo`),
  `.d.ts` files, minified files (`*.min.js`, very long lines) and files marked as generated. Each
  skipped file is listed under the banner's warnings. Symlinks are not followed.
- It starts from entry points (a `main()`, `if __name__ == "__main__"`, project scripts, web
  routes, command line commands) and shows what they reach. If there is none, it shows every
  public function.
- In TypeScript and JavaScript the entry points are files that `package.json` runs (`bin`, `main`,
  scripts such as `tsx src/cli.ts`; built `dist/` paths are mapped back through `tsconfig.json`),
  Express, Fastify and Hono routes, NestJS controllers, Next.js route handlers, `pages/api` and
  `'use server'` functions. Imports are followed inside the project only: relative paths, tsconfig
  `paths`/`baseUrl`, `require`, re-exports and workspace packages. Nothing is installed or run.
- It recognises calls to openai, anthropic, litellm, LangChain chat models, requests and httpx
  (Python), and openai, `@anthropic-ai/sdk`, the AI SDK (`generateText`, `streamText`, ...),
  LangChain.js chat models, `fetch` and axios (TypeScript/JavaScript). A `fetch`, axios or
  `WebSocket` call to a known model API host (`api.openai.com`, `api.anthropic.com`, `openrouter.ai`,
  `generativelanguage.googleapis.com`) counts as an LLM call. It misses a client that a helper
  function returns, or that arrives in a parameter without a type.
- A TypeScript or JavaScript call it cannot follow (a method on a value whose type it does not
  know, a callback, a computed name) gets no arrow; the step shows how many such calls it has.
  `obj[key]()` on an object of known functions shows each of them as an uncertain arrow.
- A project function handed to a call by name (`socket.on("message", handleMessage)`,
  `tools: { search }`) gets an uncertain arrow from the function that hands it over. Such an arrow
  means "is handed to", not "is called here": the function may run later, or not at all. Only a
  name that is exactly one project function counts (not a parameter, `obj.method`, or a reassigned
  name), and the walkthrough still says "calls". Functions written inline in a call are part of the
  code around them: in a function, that function; at the top of a file, the file's top-level code.
- React components and hooks are not entry points, so `fetch` calls made in the browser show only
  when server code reaches them. Next.js route handlers, `pages/api` and server actions are.
- A value made in one file and used in another loses its type: a client exported from a helper file
  (`export const client = twilio(...)`), a lookup in a list of handlers (`handlers.find(...)`) or a
  method on a parameter (`res.json`, `stream.write`) is counted as a call it could not trace.
  `new Foo().send()` is followed only to a method that `Foo` itself defines.
- In `package.json` scripts, options that take a value (`nodemon --watch 'src/**/*' --exec
  ts-node src/server.ts`) can hide the file the script runs; a warning then names the script.
- In Rust it reads `Cargo.toml` files (workspaces too) but never runs `cargo` or `rustc`. It skips
  `target/`, `tests/`, `benches/`, `examples/`, `build.rs`, `#[cfg(test)]` modules and `#[test]`
  functions. Entry points: `fn main` of each binary (`src/main.rs`, `src/bin/`, `[[bin]]`), Axum
  and Actix routes, and clap commands; a library with none of these shows its `pub` functions.
  Names are followed through `mod`, `use` (also `pub use` and globs) and the other crates of a
  workspace.
- It recognises async-openai, openai-api-rs, anthropic-sdk, genai, ollama-rs, reqwest and ureq
  calls (Rust). A `reqwest` or `ureq` call whose URL is written in the code and points at a model
  API (`api.openai.com`, `api.anthropic.com`, `openrouter.ai`,
  `generativelanguage.googleapis.com`) counts as an LLM call. rig-core is not recognised.
- In Rust, a trait method called on a value whose type parsing cannot see (`dyn Trait`,
  `impl Trait`, or no type at all) shows every `impl` of that trait as an uncertain arrow. Inside a
  macro (`println!`, `vec!`, `try_join!`, ...) only a plain `name(...)` call and `self.method(...)`
  are followed, as likely arrows; `user.id()` inside `sqlx::query!(...)` is not.
  Generic functions, closures, function pointers and methods on values of unknown type get no
  arrow and count as calls that could not be traced.
- In Rust, code that a framework or a trait conversion calls for you is not reached: Axum
  extractors (`impl FromRequestParts for AuthUser`), `IntoResponse`, `From` impls used by `?` or
  `.into()`, serde's `Serialize`. A method of a project trait implemented for a library type
  (`.on_constraint(...)` on a sqlx `Result`) counts as a call it could not trace. A model name
  set at run time (`.model(&self.model)` on a request builder) is not shown.
- **Make runnable** turns LLM and HTTP steps of any language into nodes, but only Python functions
  can become code nodes. **Record a run** is for maps with Python code only, for now.
- To run an imported function that needs its own packages, install them into `.venv`, or give the
  import a **Python path** (the full path of that project's `python`).

## Test

```sh
.venv/bin/pytest backend
cd frontend && npm test && npm run typecheck && npm run lint && npm run build
```

The tests need no API key and never start Claude Code.

## Changing the flow format

`backend/pipelens/flow/schema.py` is the single source of truth. After changing it:

```sh
.venv/bin/python -m pipelens.flow.export     # writes schema/*.json
cd frontend && npm run gen:types             # writes src/flow/types.gen.ts
```

Commit the generated files with your change. Tests on both sides fail if one is out of date.

## Folders

| Folder | What is in it |
|---|---|
| `backend/pipelens/api/` | HTTP and WebSocket routes |
| `backend/pipelens/flow/` | the flow format and its checks |
| `backend/pipelens/runner/` | runs a flow, one executor per node type |
| `backend/pipelens/importer/` | turns Python, TypeScript, JavaScript and Rust code into a map (`languages/` has one adapter per language) |
| `backend/pipelens/store/` | SQLite |
| `frontend/src/` | the React app |
| `samples/` | example flows and projects |
| `data/` | made at run time; delete it to start from nothing |
