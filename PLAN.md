# pipelens — Plan v1

Status: **approved 2026-12-07** with changes (read-only import map + "Make runnable", edge kinds, local token security, public-function fallback, board worktrees). Decisions are in section 6.2.

pipelens is a local web app with two halves that share **one flow format**:

1. **Builder** — drag nodes onto a canvas, connect them, run the pipeline, and watch each node light up as it runs.
2. **Importer** — point it at a Python project (folder or git URL). It maps entry points, functions, calls and LLM/API calls, and shows them on the same canvas. You can then edit and run it.

The flow format is the heart. Builder, importer and runner all read and write it.

---

## 1. Architecture

### 1.1 The big picture

```
 Browser (React + React Flow)                        Backend (FastAPI, Python 3.13)
 ┌──────────────────────────────┐   REST /api/*     ┌───────────────────────────────┐
 │ Canvas   (builder + imported)│ ───────────────▶ │ api/       routes              │
 │ Side panels (settings, logs, │                   │ flow/      schema (Pydantic)   │──▶ schema/flow.schema.json
 │   source viewer)             │ ◀─────────────── │ runner/    engine + executors  │        │
 │ Import dialog                │   WebSocket       │ importer/  ast facts → LLM     │        ▼
 └──────────────────────────────┘   run events      │ store/     SQLite              │   frontend/src/flow/types.gen.ts
                                                    │ llm.py     LiteLLM→OpenRouter  │   (generated TS types)
                                                    └───────────────────────────────┘
                                                        │ code node            │ importer
                                                        ▼                      ▼
                                                 separate python process   git clone / read folder
                                                 (time limit, NO sandbox)  (parse only, never execute)
```

- One user, on their own machine. The backend listens on `127.0.0.1` only. No accounts.
- REST for saving, loading, starting and stopping things.
- One WebSocket per run, for live status events.
- SQLite file in `data/pipelens.db` holds flows, runs, run events and imports.

### 1.2 Folders and their jobs

| Folder | Job |
|---|---|
| `backend/` | The Python app. Has its own `pyproject.toml`. The venv lives in `.venv/` at repo root. |
| `backend/pipelens/main.py` | Creates the FastAPI app, mounts routes. |
| `backend/pipelens/api/` | HTTP + WebSocket routes: `flows.py`, `runs.py`, `imports.py`, `ws.py`. Thin: they call the modules below. |
| `backend/pipelens/flow/` | **The flow format.** `schema.py` (Pydantic models), `validate.py` (graph checks), `migrate.py` (old versions → current), `export.py` (writes JSON Schema). |
| `backend/pipelens/runner/` | Runs a flow. `engine.py` (order, concurrency, cancel), `events.py` (event models), `executors/` (one file per node type), `code_host.py` (the child process for the code node). |
| `backend/pipelens/importer/` | Turns Python code into a flow. `fetch.py`, `parse.py`, `detect.py`, `graph.py`, `name.py`, `to_flow.py` (see section 4). |
| `backend/pipelens/store/` | SQLite access with the standard `sqlite3` module. No ORM. |
| `backend/pipelens/llm.py` | The only place that calls LiteLLM. Easy to fake in tests. |
| `backend/tests/` | pytest. Mirrors the package folders. |
| `schema/` | **Generated** `flow.schema.json` and `run-events.schema.json`. Committed to git. Never edit by hand. |
| `frontend/` | Vite + React + TypeScript app. |
| `frontend/src/flow/` | `types.gen.ts` (generated from `schema/`), helpers to convert flow ⇄ React Flow nodes/edges. |
| `frontend/src/canvas/` | React Flow canvas, one custom node component per node type, node palette. |
| `frontend/src/panels/` | Node settings forms, run log panel, source viewer for imported nodes. |
| `frontend/src/run/` | WebSocket client, run state (which node is running/done/failed). |
| `frontend/src/importer/` | Import dialog, "best guess" banner. |
| `frontend/src/layout/` | elkjs auto-layout. |
| `samples/support_bot/` | Small Python project used to test the importer (section 4.3). |
| `samples/flows/` | Example flow JSON files. Used by tests on both sides. |
| `data/` | Runtime data (SQLite DB, cloned repos). In `.gitignore`. |

### 1.3 How the schema gets to the frontend

1. Pydantic models in `backend/pipelens/flow/schema.py` are the single source of truth.
2. `.venv/bin/python -m pipelens.flow.export` writes `schema/flow.schema.json` and `schema/run-events.schema.json`.
3. `npm run gen:types` (in `frontend/`) runs `json-schema-to-typescript` and writes `frontend/src/flow/types.gen.ts`.
4. Guard rails:
   - a pytest test fails if `schema/*.json` is out of date with the Pydantic models;
   - a Vitest test fails if `types.gen.ts` is out of date with `schema/*.json`;
   - both sides load every file in `samples/flows/` and must accept it.

---

## 2. The flow format (draft, `schema_version: 1`)

### 2.1 Main ideas

- A **flow** has **nodes** and **edges**.
- A **node** has a `type`, a list of input **ports**, a list of output **ports**, and type-specific **settings**.
- An **edge** has a `kind`:
  - `data` — connects one output port to one input port. A value flows along it. Used in pipelines.
  - `calls` — "function A calls function B". No value flows. Used only in imported maps. Port handles are empty.
- Edge field names match React Flow (`source`, `sourceHandle`, `target`, `targetHandle`), so converting is trivial.
- A flow has a **mode** in `meta.mode`:
  - `pipeline` — editable and runnable. Only `data` edges.
  - `map` — what the importer makes. **Read-only** on the canvas (you can pan, select, move and inspect, but not edit or run). Only `calls` edges and `step` nodes.
- A map turns into a pipeline only through the explicit **"Make runnable"** action (section 4.2).
- A node can carry **source refs** (file + lines). Imported nodes must have at least one.
- Every value that flows along an edge is plain JSON.
- `schema_version` is an integer. When it changes, `migrate.py` gets a function that upgrades the old shape. Loading always migrates first.

### 2.2 Port data types

| Type | Meaning | Can connect to |
|---|---|---|
| `text` | a string | `text`, `any` |
| `json` | any JSON value | `json`, `any` |
| `messages` | list of `{role, content}` chat messages | `messages`, `any` |
| `documents` | list of `{id, text, score, meta}` | `documents`, `json`, `any` |
| `bool` | true/false | `bool`, `any` |
| `any` | anything | everything |

### 2.3 Node types

| Type | Inputs | Outputs | Key settings |
|---|---|---|---|
| `input` | — | one per field | `fields: [{name, type, default}]` |
| `prompt` | one per `{{ variable }}` in template | `prompt: text` or `messages` | `template`, `system` (optional), `as_messages: bool` |
| `llm` | `prompt: text \| messages` | `text: text`, `raw: json` | `model`, `temperature`, `max_tokens`, `json_mode`, `retries`, `timeout_s` |
| `retriever` | `query: text` | `documents` | `collection`, `top_k` |
| `http` | named vars used in url/body | `body: json`, `status: json` | `method`, `url` (template), `headers`, `body` (template), `timeout_s` |
| `code` | named vars | named outputs | `mode: "inline" \| "function"`, `code` or `{project_id, module, qualname}`, `timeout_s` |
| `condition` | `value: any` | `true: any`, `false: any` | `rules: [{path, op, value}]`, `combine: "all" \| "any"` |
| `output` | one or more | — | `fields` |
| `step` | — | — | **Map only.** `kind: "entry" \| "function" \| "llm_call" \| "http_call"`, `summary`, `fact_ids`, `llm_hint` |

Ports for `input`, `prompt`, `http`, `code` and `output` depend on settings. The ports are still stored in the file, so a flow file is readable on its own. The validator checks that stored ports match the settings.

### 2.4 Pydantic draft

```python
# backend/pipelens/flow/schema.py  (draft, shortened)
from typing import Annotated, Literal, Union
from pydantic import BaseModel, Field

SCHEMA_VERSION = 1
PortType = Literal["text", "json", "messages", "documents", "bool", "any"]

class Port(BaseModel):
    name: str                      # unique within the node's inputs (or outputs)
    type: PortType = "any"
    required: bool = True

class SourceRef(BaseModel):
    file: str                      # path relative to the imported project root
    line: int                      # 1-based
    end_line: int
    symbol: str | None = None      # e.g. "answer.build_reply"

class Position(BaseModel):
    x: float
    y: float

class NodeBase(BaseModel):
    id: str
    label: str
    position: Position
    inputs: list[Port] = []
    outputs: list[Port] = []
    source_refs: list[SourceRef] = []
    notes: str = ""

class LlmSettings(BaseModel):
    model: str = "openrouter/anthropic/claude-haiku-5.5"   # LiteLLM model name
    temperature: float = 0.2
    max_tokens: int | None = None
    json_mode: bool = False
    retries: int = 1
    timeout_s: float = 60

class LlmNode(NodeBase):
    type: Literal["llm"]
    settings: LlmSettings

# ... InputNode, PromptNode, RetrieverNode, HttpNode, CodeNode, ConditionNode, OutputNode

Node = Annotated[
    Union[InputNode, PromptNode, LlmNode, RetrieverNode,
          HttpNode, CodeNode, ConditionNode, OutputNode, StepNode],
    Field(discriminator="type"),
]

class StepSettings(BaseModel):     # map-only node
    kind: Literal["entry", "function", "llm_call", "http_call"]
    summary: str = ""
    fact_ids: list[str] = []
    llm_hint: dict[str, str] = {}  # literal args found by parsing, e.g. {"model": "gpt-4o-mini"}

class StepNode(NodeBase):
    type: Literal["step"]
    settings: StepSettings

class Edge(BaseModel):
    id: str
    kind: Literal["data", "calls"] = "data"
    source: str                      # node id
    sourceHandle: str | None = None  # output port name (data edges only)
    target: str
    targetHandle: str | None = None  # input port name (data edges only)
    confidence: Literal["exact", "likely", "unknown"] = "exact"  # used by calls edges

class FlowMeta(BaseModel):
    mode: Literal["pipeline", "map"] = "pipeline"
    origin: Literal["builder", "import"] = "builder"
    import_id: str | None = None
    best_guess: bool = False       # true for imported flows → UI shows a banner

class Flow(BaseModel):
    schema_version: Literal[1] = 1
    id: str
    name: str
    description: str = ""
    nodes: list[Node]
    edges: list[Edge]
    meta: FlowMeta = FlowMeta()
```

### 2.5 Graph rules (checked by `validate.py`, not by JSON Schema)

All flows:

1. Node ids and edge ids are unique.
2. Each edge points to existing nodes.

`pipeline` flows:

3. Only `data` edges, no `step` nodes.
4. Each edge's handles exist as ports. Port types are compatible (table 2.2).
5. Each input port gets at most one edge. Each `required` input gets exactly one.
6. No cycles (no loops in v1).
7. At least one `input` node and one `output` node.

`map` flows:

8. Only `step` nodes and `calls` edges. Handles are empty. Cycles are allowed (recursion is real).

The runner refuses any flow whose mode is not `pipeline`.

Errors come back as a list: `{node_id, port?, message}`. The canvas paints those nodes red.

### 2.6 Example pipeline

"Answer a question in one sentence": input → prompt → llm → output. File: `samples/flows/qa_simple.json`.

```json
{
  "schema_version": 1,
  "id": "flow_qa_simple",
  "name": "Simple Q&A",
  "description": "Ask a model one question.",
  "meta": { "mode": "pipeline", "origin": "builder", "best_guess": false },
  "nodes": [
    {
      "id": "in", "type": "input", "label": "Question",
      "position": { "x": 0, "y": 0 },
      "outputs": [{ "name": "question", "type": "text" }],
      "settings": { "fields": [{ "name": "question", "type": "text", "default": "Why is the sky blue?" }] }
    },
    {
      "id": "p1", "type": "prompt", "label": "Build prompt",
      "position": { "x": 260, "y": 0 },
      "inputs":  [{ "name": "question", "type": "text" }],
      "outputs": [{ "name": "prompt", "type": "messages" }],
      "settings": {
        "system": "You answer in one short sentence.",
        "template": "Question: {{ question }}",
        "as_messages": true
      }
    },
    {
      "id": "llm1", "type": "llm", "label": "Ask model",
      "position": { "x": 520, "y": 0 },
      "inputs":  [{ "name": "prompt", "type": "messages" }],
      "outputs": [{ "name": "text", "type": "text" }, { "name": "raw", "type": "json", "required": false }],
      "settings": { "model": "openrouter/anthropic/claude-haiku-5.5", "temperature": 0.2, "retries": 1, "timeout_s": 60 }
    },
    {
      "id": "out", "type": "output", "label": "Answer",
      "position": { "x": 780, "y": 0 },
      "inputs": [{ "name": "answer", "type": "text" }],
      "settings": { "fields": ["answer"] }
    }
  ],
  "edges": [
    { "id": "e1", "kind": "data", "source": "in",   "sourceHandle": "question", "target": "p1",   "targetHandle": "question" },
    { "id": "e2", "kind": "data", "source": "p1",   "sourceHandle": "prompt",   "target": "llm1", "targetHandle": "prompt" },
    { "id": "e3", "kind": "data", "source": "llm1", "sourceHandle": "text",     "target": "out",  "targetHandle": "answer" }
  ]
}
```

An imported map (`meta.mode = "map"`) uses `step` nodes and `calls` edges:

```json
{
  "id": "s_classify", "type": "step", "label": "Classify the ticket",
  "position": { "x": 0, "y": 0 },
  "source_refs": [{ "file": "support_bot/classify.py", "line": 12, "end_line": 31, "symbol": "classify.classify_ticket" }],
  "settings": { "kind": "llm_call", "summary": "Asks a model which category a ticket is.",
                "fact_ids": ["f12", "f13"], "llm_hint": { "model": "gpt-4o-mini" } }
}
```

```json
{ "id": "c1", "kind": "calls", "source": "s_main", "target": "s_classify", "confidence": "exact" }
```

---

## 3. How the runner works

### 3.1 Order of nodes

1. Load flow → migrate → validate (section 2.5). If the flow is invalid or its `mode` is not `pipeline`, the run is refused and the errors are returned.
2. Save a **snapshot** of the flow in the `runs` table. Later edits do not change a past run.
3. Build the dependency graph from edges.
4. A node is **ready** when every connected input has a value.
5. The engine starts every ready node as an `asyncio` task. Independent branches run **in parallel** (limit: 4 at once).
6. When a node finishes, its output values are stored and the next ready nodes start.
7. The run ends when no node is running and none is ready.

**Condition node:** it puts the value on `true` or `false`. Nodes fed only by the branch not taken are marked **skipped**, and skipping spreads downstream. An `output` node with some inputs skipped still runs with what it has.

### 3.2 What each executor looks like

```python
async def run(node: Node, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    ...  # returns {output_port_name: value}
```

`ctx` lets the executor send logs and tokens (`ctx.emit(...)`) and check for cancel.

| Node | What it does |
|---|---|
| `prompt` | Renders the template with Jinja2 `SandboxedEnvironment`. |
| `llm` | `litellm.acompletion(model=..., stream=True)`. Streams tokens as events. Key in `OPENROUTER_API_KEY` (`.env`). |
| `retriever` | v1: keyword search (BM25) over text files uploaded to a named collection (see open question Q3). |
| `http` | `httpx.AsyncClient` call with templated url/body. |
| `code` | Starts `python -I -m pipelens.runner.code_host` as a **separate process**. Inputs go in as JSON on stdin, outputs come back as JSON on stdout. Killed after `timeout_s` (default 10 s). **No sandbox in v1** — the UI says so on the node and in the settings panel. |
| `condition` | Checks simple rules like `{path: "label", op: "==", value: "refund"}`. Ops: `== != > < >= <= contains matches exists`. No Python `eval`. |

### 3.3 Streaming status

- Every event has `run_id`, `seq` (1, 2, 3…), `ts`, `type`.
- Every event is saved to the `run_events` table **and** pushed on the WebSocket `/api/runs/{run_id}/events`.
- If the browser reconnects, it sends `?after_seq=N` and gets the missed events first. So a page refresh does not lose the run.

| Event | Extra fields | Canvas effect |
|---|---|---|
| `run_started` | `flow_id` | toolbar shows "Running" |
| `node_started` | `node_id` | node glows (Motion pulse) |
| `node_log` | `node_id`, `message` | line in run log |
| `node_token` | `node_id`, `text` | text grows inside node preview |
| `node_finished` | `node_id`, `outputs_preview`, `duration_ms`, `tokens?`, `cost_usd?` | node turns green, edges out animate |
| `node_skipped` | `node_id`, `reason` | node greys out |
| `node_failed` | `node_id`, `error: {kind, message, detail}` | node turns red, error on hover |
| `run_finished` | `status: succeeded \| failed \| cancelled`, `outputs` | toolbar shows result |

Event models are Pydantic too and exported to `schema/run-events.schema.json`, so the frontend can be built against fake events before the runner exists.

### 3.4 Errors

- `llm` and `http` retry up to `retries` times on network errors, 429 and 5xx.
- If a node still fails: `node_failed`, then the **whole run stops** (v1 rule: fail fast). Running nodes are cancelled. Waiting nodes get `node_skipped (upstream failed)`. The run ends `failed`.
- Error `kind` is one of: `validation`, `timeout`, `llm`, `http`, `code`, `cost_cap`, `cancelled`, `internal`.
- **Cost cap:** the runner adds up `cost_usd` from LLM calls. Past the cap ($0.50 per run by default, editable per flow) the run stops with a `cost_cap` error. The `code` kind includes the Python traceback.

### 3.5 Stopping a run

- "Stop" button → `POST /api/runs/{id}/cancel`.
- The engine cancels all running `asyncio` tasks. The code node kills its child process (and its process group).
- Run ends with `run_finished(status="cancelled")`.
- On backend restart, any run still marked `running` in SQLite is set to `failed` with "server restarted".

### 3.6 Local security

pipelens can run code on your machine, so the backend must only accept requests from **your** pipelens UI. Otherwise any website open in your browser could call `127.0.0.1:8000`.

1. The backend binds to `127.0.0.1` only.
2. **Token.** On first start the backend writes a random token (`secrets.token_urlsafe(32)`) to `data/token` (file mode `0600`). Every `/api/*` request and WebSocket must send it in the `X-Pipelens-Token` header. The comparison uses `hmac.compare_digest`. Wrong or missing → `401`.
3. **Host check.** `Host` must be `127.0.0.1:<port>` or `localhost:<port>`. Otherwise → `403`. This blocks DNS rebinding.
4. **Origin check.** If an `Origin` header is present, it must be the pipelens UI origin (`http://localhost:5173` or `http://127.0.0.1:5173` in dev). Otherwise → `403`. This applies to WebSockets too.
5. **Dev proxy.** `frontend/vite.config.ts` reads `../data/token` and adds the header to every proxied `/api` request, including WebSocket upgrades. The token never reaches browser JavaScript.
6. No CORS headers are sent. `/api/health` also needs the token. A curl check looks like: `curl -H "X-Pipelens-Token: $(cat data/token)" http://127.0.0.1:8000/api/health`.

### 3.7 API contract (shared by all tracks)

All under `/api`, JSON. From M2 on, every request needs the token (section 3.6). Paths come from `pipelens/config.py` (`Settings`).

| Method + path | Body | Answer | Owner |
|---|---|---|---|
| `GET /health` | — | `{status, version, schema_version}` | done |
| `POST /flows/validate` | `Flow` | `{ok, errors: FlowError[]}` (always 200) | done |
| `GET /flows` | — | `[{id, name, mode, updated_at}]` | runner |
| `POST /flows` | `Flow` | `201 Flow`. Shape must parse (else 422); graph errors are allowed (work in progress). | runner |
| `GET /flows/{id}` · `PUT /flows/{id}` · `DELETE /flows/{id}` | `Flow` for PUT | `Flow` · `Flow` · `204` | runner |
| `POST /runs` | `{flow_id?, flow?, inputs: {name: value}}` (one of flow_id/flow) | `201 {run_id}`; `422 {errors: FlowError[]}` if invalid or a map | runner |
| `GET /runs/{id}` | — | `{id, flow_id, status: running\|succeeded\|failed\|cancelled, started_at, finished_at, events: RunEvent[]}` | runner |
| `POST /runs/{id}/cancel` | — | `202` | runner |
| `WS /runs/{id}/events?after_seq=N` | — | one `RunEvent` JSON per message; server closes after `run_finished` | runner |
| `GET /collections` · `PUT /collections/{name}` | `{documents: [{id, text, meta?}]}` for PUT | `[{name, count}]` · `{name, count}` | runner |
| `POST /imports` | `{path?, git_url?, include_snippets: false, python_path?}` | `202 {import_id}` | importer |
| `GET /imports/{id}` | — | `{id, status: pending\|parsing\|naming\|done\|failed, source, warnings: [], no_entry_points, flow: Flow\|null, error}` | importer |
| `GET /imports/{id}/source?file=&start=&end=` | — | `{file, start, end, lines: [str]}` (path must stay inside the project) | importer |
| `POST /imports/{id}/make-runnable` | `{step_ids: [str]}` | `201 Flow` (new pipeline, saved) | importer (M8) |

---

## 4. How the importer works

**Rule: facts come from parsing. The LLM only names and groups them.** The importer never runs the imported code.

### 4.1 Steps

| # | Step | Module | Output |
|---|---|---|---|
| 1 | **Fetch.** Folder path → read in place. Git URL → `git clone --depth 1` into `data/imports/<id>/`. Limits: 2,000 `.py` files, 20 MB. Skip `.venv`, `venv`, `.git`, `node_modules`, `build`, `dist`; skip `tests/` by default. | `fetch.py` | list of files |
| 2 | **Parse.** `ast.parse` each file. A syntax error is recorded as a warning; the file is skipped, the import goes on. | `parse.py` | ASTs |
| 3 | **Collect facts.** Per module: imports (with alias map), classes, functions and methods (qualified name, args, docstring, decorators, start/end line), and every call inside each function (callee text + line). | `parse.py` | `Fact` list |
| 4 | **Detect LLM/API calls.** Resolve the import aliases, then match a pattern table. Pull out literal args like `model="..."` when they are constants. | `detect.py` | facts tagged `llm_call` / `http_call` |
| 5 | **Find entry points.** `if __name__ == "__main__":`, `[project.scripts]` in pyproject, FastAPI/Flask route decorators, click/typer commands, a top-level `main()`. **If none are found**, every public function (name not starting with `_`, in a module whose name does not start with `_`) becomes a root, and the UI says "No entry points found — showing all public functions". | `graph.py` | roots |
| 6 | **Build the call graph.** Resolve each call: same-module name, `from x import y`, `module.func`, `self.method` inside a class. Each edge gets `confidence: exact \| likely \| unknown`. Unresolved calls (e.g. `getattr`) stay as `unknown`. Keep only what is reachable from the roots (entry points, or all public functions). | `graph.py` | **FactGraph** (deterministic JSON) |
| 7 | **Name and group (LLM).** Send the FactGraph (names, docstrings, call edges, LLM-call markers — **not** full source by default) to the LLM. Ask for JSON: `steps: [{title, description, fact_ids}]`. Check it with Pydantic: every `fact_id` must exist, each fact at most in one step, no empty steps. Ungrouped facts get their own step. If the LLM fails or there is no API key: fallback = one step per function, named after the function. | `name.py` | Step list |
| 8 | **Make the map.** Each step → a `step` node. Its `kind` is `llm_call` if it holds an LLM call, `http_call` if it holds an HTTP call, `entry` for entry points, else `function`. `calls` edges between steps come **from the call graph only**, never from the LLM; a merged edge keeps the weakest `confidence`. Every node gets `source_refs`. `meta.mode = "map"`, `meta.best_guess = true`. | `to_flow.py` | `Flow` (map) |
| 9 | **Show (read-only).** Frontend lays it out with elkjs (layered, left → right). A yellow banner says: *"This map is a best guess. Python is dynamic, so some calls may be missing or wrong. Dashed edges are uncertain. Arrows mean 'calls', not data."* Editing tools and Run are disabled. Click a node → side panel shows the source lines. | frontend | canvas |

LLM/API patterns detected in v1 (in `detect.py`, a plain table, easy to extend):

| Library | Patterns |
|---|---|
| openai | `OpenAI()` / `AsyncOpenAI()` clients → `.chat.completions.create`, `.responses.create`, `.embeddings.create` |
| anthropic | `Anthropic()` / `AsyncAnthropic()` clients → `.messages.create`, `.messages.stream` |
| litellm | `litellm.completion`, `acompletion`, `embedding` |
| langchain | `ChatOpenAI`, `ChatAnthropic`, any `Chat*` model → `.invoke`, `.ainvoke`, `.stream`; `LLMChain(...).run` |
| HTTP | `requests.get/post/...`, `httpx.get/post/...`, `httpx.Client().get/...` |

### 4.2 "Make runnable": from map to pipeline

A map shows **who calls whom**. A pipeline needs **which data goes where**. Parsing cannot know the data flow reliably, so the user wires it.

1. On the map, the user selects steps and clicks **"Make runnable"**.
2. A dialog warns: *"Running these steps will run code from <project> on your machine without a sandbox."*
3. pipelens creates a **new** flow (`mode: "pipeline"`, `origin: "import"`, same `import_id`). The map stays unchanged.
4. Each selected step becomes normal node(s), in the same layout order:

| Step kind | Becomes | Prefilled from parsing |
|---|---|---|
| `llm_call` | `prompt` + `llm` pair | model if it was a literal (else the default `openrouter/anthropic/claude-haiku-5.5`), prompt text if literal |
| `http_call` | `http` | method and URL if literal |
| `function` / `entry` | `code` in `function` mode | `module`, `qualname`; input ports = function parameters |

5. An `input` node and an `output` node are added. **No data edges are created** (except prompt → llm inside a pair). The user wires the rest; the validator shows what is missing.
6. Every new node keeps its `source_refs`, so "show source" still works.
7. `code` nodes in `function` mode import `module.qualname` from the project folder (project root on `sys.path`) in the child process and call it with the node inputs as keyword args. They use pipelens' `.venv`, or the import's optional "python path" setting (Q1). Missing packages show as a clear `code` error ("ModuleNotFoundError: openai — install it in pipelens' .venv or set this import's python path").
8. Where the project lives: each import has `data/imports/<import_id>/project.json` = `{"root": "<dir put on sys.path>", "python_path": null | "<python executable>"}`, written by the importer after fetching. Git clones live in `data/imports/<import_id>/src/`. If `project.json` is missing, the node fails with "Import not found. Re-import the project." When a custom python is used, the child runs pipelens' `code_host.py` by file path.

### 4.3 Sample project: `samples/support_bot/`

A tiny customer-support bot (~150 lines), built to hit every importer feature. A second tiny folder, `samples/no_entry_lib/` (two modules with public and `_private` functions, no entry point), tests the public-function fallback.

```
samples/support_bot/
  pyproject.toml          # [project.scripts] support-bot = "support_bot.main:main"
  support_bot/
    __init__.py
    main.py               # entry point: main() and if __name__ == "__main__"
    classify.py           # openai client.chat.completions.create(model="...") → llm_call
    retrieve.py           # plain keyword search over FAQ list → normal function
    answer.py             # anthropic client.messages.create → llm_call; calls retrieve
    tools.py              # requests.get to an order-status API → http_call
    router.py             # picks a handler via a dict + getattr → "unknown" edge on purpose
    faq.json
```

Tests check the **FactGraph** against a stored snapshot (`backend/tests/importer/support_bot.facts.json`): exact functions, line numbers, LLM calls, and the one `unknown` edge. The LLM step is tested with a fake LLM.

---

## 5. Milestones

Each is 1–2 days. "Done when" checks are things you can run or click.

Setup assumed: `python3 -m venv .venv && .venv/bin/pip install -e "backend[dev]"`, and `cd frontend && npm install`.

| # | Milestone | Days | Depends on | Parallel? |
|---|---|---|---|---|
| M0 | Skeleton | 1 | — | no |
| M1 | Flow format + event format | 1–2 | M0 | no (everything needs it) |
| M2 | Runner core + WebSocket | 2 | M1 | **Track A** (worker in its own worktree) |
| M3 | Node executors (llm, prompt, http, code, condition, retriever) | 2 | M2 | Track A |
| M4 | Builder canvas: edit, save, load | 2 | M1 | **Track B** (worker in its own worktree) |
| M5 | Live run view | 1–2 | M4 + M2 | Track B (after M2 merges) |
| M6 | Importer facts (steps 1–6) + sample project | 2 | M1 | **Track C** (worker in its own worktree) |
| M7 | Importer LLM grouping + flow + API (steps 7–8) | 1–2 | M6 | Track C |
| M8 | Importer UI (read-only map) + source viewer + "Make runnable" | 2 | M4 + M5 + M7 | after B and C |
| M9 | End-to-end polish | 1–2 | all | no |

How the work is done:

- The lead builds **M0 and M1** alone, then reports to you **before** starting the tracks.
- After your OK, the lead spawns one board worker per track with `member_spawn` and `workspace: "worktree"`. The board creates the git worktree and branch. Nobody runs `git worktree add` by hand.
- Workers never start long-running servers (uvicorn, `npm run dev`) in the foreground. They run them in the background with a timeout, or test with pytest/Vitest and `curl` against a background server, and stop them after.
- Each worker reports back when its "done when" checks pass. The lead reviews and merges into `main`.

Total: about 10–12 working days alone, about 7–8 with three tracks.

### M0 — Skeleton
- Folders from section 1.2. `pyproject.toml` with FastAPI, uvicorn, pydantic, litellm, httpx, jinja2, pytest, pytest-asyncio. Vite React TS app with React Flow, elkjs, Motion, Vitest.
- `GET /api/health`. Vite proxies `/api` to `127.0.0.1:8000`. (Token, Host and Origin checks come in M2.)
- **Done when:**
  - `.venv/bin/pytest backend` → passes (1 health test).
  - `cd frontend && npm test` → passes (1 smoke test).
  - `.venv/bin/uvicorn pipelens.main:app --app-dir backend` + `npm run dev` → open http://localhost:5173, page says "pipelens · backend ok".

### M1 — Flow format + event format
- Pydantic models (section 2.4), including edge `kind` (`data` | `calls`), `meta.mode` and the `step` node. `validate.py`, `migrate.py` (v1 only, with a test for the hook), `export.py`, run-event models.
- `npm run gen:types`. Drift tests on both sides.
- `samples/flows/qa_simple.json` + 2 more valid pipelines + 1 valid map + broken ones (cycle, bad port type, missing edge, `calls` edge in a pipeline, `llm` node in a map…).
- **Done when:**
  - `.venv/bin/python -m pipelens.flow.export` writes `schema/flow.schema.json` and `schema/run-events.schema.json`.
  - `npm run gen:types` writes `frontend/src/flow/types.gen.ts`; `npx tsc --noEmit` passes.
  - `.venv/bin/pytest backend/tests/flow` passes: valid samples load, each broken sample gives the expected error.
  - Change a field in `schema.py` without re-exporting → `pytest` fails with "schema out of date".

### M2 — Runner core + WebSocket (Track A)
- Engine: ready-queue, parallel branches, skip, fail-fast, cancel. SQLite tables `flows`, `runs`, `run_events`. Flow CRUD routes. Run routes + WebSocket with `after_seq` replay.
- Local security (section 3.6): token in `data/token`, `X-Pipelens-Token` header, Host and Origin checks on HTTP and WebSocket. The Vite proxy adds the token.
- Uses stub executors (echo / sleep / fail) for testing.
- **Done when:**
  - `.venv/bin/pytest backend/tests/runner` passes: order, parallel branches, condition skip, fail-fast, cancel, replay after reconnect, a `map` flow is refused.
  - `.venv/bin/pytest backend/tests/security` passes: missing or wrong token → 401; `Host: evil.com` → 403; `Origin: https://evil.com` → 403 on HTTP **and** WebSocket; right token + localhost → 200; `data/token` has mode 0600.
  - `curl -H "X-Pipelens-Token: $(cat data/token)" -X POST localhost:8000/api/runs -d @samples/flows/qa_simple.json -H 'content-type: application/json'` returns a `run_id`, and `GET /api/runs/<id>` shows the events in order.

### M3 — Node executors (Track A)
- Real `prompt`, `llm` (LiteLLM, streaming), `http`, `code` (child process + timeout + kill), `condition`, `retriever` (BM25), `input`, `output`.
- Tests use LiteLLM's `mock_response` — no API key needed in tests.
- **Done when:**
  - `.venv/bin/pytest backend/tests/executors` passes, including: code node killed after 1 s on `while True: pass`; cancel kills the child process.
  - With `OPENROUTER_API_KEY` in `.env`: `curl` a run of `qa_simple.json` → `run_finished` with a real one-sentence answer.

### M4 — Builder canvas (Track B)
- Palette with 8 node types, drag onto canvas, connect ports (incompatible ports refuse to connect), settings form per node type, delete, undo/redo (basic), save/load via REST, "Auto layout" button (elkjs), validation errors painted red.
- **Done when:**
  - `npm test` passes (flow ⇄ React Flow conversion round-trips every file in `samples/flows/`).
  - You can click: build input → prompt → llm → output, save, reload the page, and it is still there.
  - Dragging an edge from a `text` port to a `documents` port is refused.
  - "Export JSON" gives a file that `pytest`'s validator accepts.

### M5 — Live run view (Track B, needs M2)
- "Run" button opens an inputs form, starts the run, opens the WebSocket. Node states: idle / running (pulse) / done (green) / failed (red) / skipped (grey). Token streaming in the LLM node. Run log panel. "Stop" button.
- **Done when:**
  - Click Run on `qa_simple`: nodes light up one after another, LLM text streams in, output panel shows the answer.
  - Add a code node with `import time; time.sleep(30)`, click Run, click Stop → node turns grey/red within 1 s, run shows "cancelled".
  - Refresh the page mid-run → states come back (replay).

### M6 — Importer facts (Track C)
- `samples/support_bot/`. `fetch.py`, `parse.py`, `detect.py`, `graph.py`. FactGraph model.
- **Done when:**
  - `.venv/bin/python -m pipelens.importer.cli samples/support_bot --facts` prints the FactGraph JSON.
  - `.venv/bin/pytest backend/tests/importer` passes: snapshot matches; 2 `llm_call` facts and 1 `http_call` found with right file and line; the `getattr` call is `unknown`; a file with a syntax error is a warning, not a crash.
  - Works on a git URL: `... cli https://github.com/<some small public repo>` finishes in under 30 s.

### M7 — Importer grouping + flow (Track C)
- `name.py` (LLM grouping + checks + fallback), `to_flow.py`, routes `POST /api/imports`, `GET /api/imports/{id}`, `GET /api/imports/{id}/source`.
- **Done when:**
  - `pytest` passes: with a fake LLM that returns a made-up `fact_id`, the import still succeeds and the bad id is dropped; with no API key, the fallback flow is produced.
  - `... cli samples/support_bot --flow` prints a `map` flow that passes the M1 validator: every node is a `step` with `source_refs`, every edge is `calls`.
  - `... cli samples/no_entry_lib --flow` shows all public functions and no `_private` ones (unless a public one calls them).

### M8 — Importer UI + "Make runnable"
- "Import" dialog (folder path or git URL), progress, opens the **read-only map**, best-guess banner, "calls" arrows (dashed for `likely`/`unknown`), source viewer panel, "no entry points" notice.
- "Make runnable" (section 4.2): select steps → warning dialog → a new pipeline flow opens in the normal, editable builder.
- **Done when:**
  - Import `samples/support_bot` → canvas shows ~5–7 named steps and the banner. Deleting a node or drawing an edge does nothing. There is no Run button on the map.
  - Click the "Classify ticket" step → the source panel shows `classify.py` with the right lines highlighted.
  - Select "Classify ticket" + "Answer", click "Make runnable" → a new editable flow opens with `prompt`+`llm` pairs (model prefilled), `input` and `output`, and no other edges. Wire them, click Run, it finishes.
  - Go back to the map: it is unchanged.

### M9 — End-to-end polish
- Import sample → edit a node → run it. Empty states, error toasts, README with setup steps.
- **Done when:**
  - Following only the README on a fresh clone, you can: import `samples/support_bot`, "Make runnable" on two steps, wire them, change the model, click Run, see it finish.
  - `.venv/bin/pytest` and `npm test` both pass on `main`.

---

## 6. Risks and open questions

### 6.1 Risks

| Risk | Impact | What we do |
|---|---|---|
| Python is dynamic; call graph misses or invents calls | Wrong map | `confidence` on edges, dashed lines, banner, every node links to source. |
| LLM invents structure in grouping | Wrong map | LLM only groups existing fact ids; edges come from parsing only; output is checked by Pydantic; fallback without LLM. |
| Code node / imported code runs without sandbox | Can harm the machine | Local-only (127.0.0.1), clear UI warnings, confirm dialog for imported code, time limit + kill. Docker sandbox is in "Later". |
| Imported project's packages not installed | "Made runnable" flows fail to run | Clear error message; optional python path per import (Q1). |
| Other websites or DNS rebinding calling the local backend | Code run on your machine | Token + Host + Origin checks (section 3.6), tested in M2. |
| Users expect imported maps to "just run" | Confusion | Map is read-only, banner says arrows mean calls; "Make runnable" is one clear button. |
| `json-schema-to-typescript` handles discriminated unions poorly | Bad TS types | Check early in M1; fall back to a small custom generator if needed. |
| LiteLLM/OpenRouter cost runaway | Money | Show tokens and cost per node; optional per-run cost cap (Q4). |
| Big repos are slow to parse | Bad UX | File/size limits in step 1; parse in a thread; progress events. |
| HTTP node can call internal addresses | Low (local app) | Accept for v1; note it. |

### 6.2 Decisions (answered 2026-12-07)

| # | Question | Decision |
|---|---|---|
| Q1 | Python used to run imported code | pipelens' `.venv`, plus an optional "python path" setting per import. |
| Q2 | Source snippets to the LLM? | Names + docstrings by default; a checkbox "include code snippets (better names)". |
| Q3 | Retriever | BM25 in v1; embeddings later. |
| Q4 | Default model / cost cap | `openrouter/anthropic/claude-haiku-5.5`; cap **$0.50 per run**, editable. |
| Q5 | Frontend state | `zustand`. |
| Q6 | Extra packages | Yes: `jinja2`, `httpx`, `rank-bm25`, `python-dotenv`, `pytest-asyncio`; npm `json-schema-to-typescript`. |
| Q7 | Git URLs | Any URL `git` can clone; no credential UI. |
| Q8 | Condition rules | Simple rules; Python expressions belong in a code node. |
| Q9 | Loops | Not in v1. |
| — | Imported flows | Read-only map with `calls` edges; "Make runnable" creates a separate pipeline (M8). |
| — | Local security | Token + Host + Origin checks (section 3.6), tests in M2. |
| — | No entry points | Keep all public functions. |
| — | Parallel work | Board workers with `workspace: "worktree"`; no foreground servers. |

## 7. Later (not in v1)

- User accounts, login, sharing flows.
- Marketplace of nodes.
- Importing languages other than Python.
- Deploying pipelines as APIs.
- Docker (or other) sandbox for the code node and imported code.
- Embeddings retriever, loops in flows, flow version history, Windows support.
