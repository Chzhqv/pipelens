# pipelens

pipelens is a local web app for LLM pipelines. It has two halves that share one flow format:

- **Builder**: put nodes on a canvas, connect them, run the pipeline and watch each node as it runs.
- **Importer**: point it at a Python project (a folder or a git URL) and get a read-only map of
  who calls whom, with the LLM and HTTP calls marked. Chosen steps can be turned into a pipeline
  ("Make runnable").

It is made for one person on their own machine. There are no accounts. The design is in
[PLAN.md](PLAN.md).

Read [Safety](#safety) before you run code from a project you do not know.

## What you need

- Linux or macOS
- Python 3.13 or newer (check with `python3 --version`; if it is older, use `python3.13` in the
  setup below)
- Node.js 22.22.2+, 24.15+ or 26+, with npm
- git (for the setup below and for importing git URLs)
- An [OpenRouter](https://openrouter.ai) API key, to run LLM nodes. Without one you can still
  build, import and run flows that have no LLM node.

## Setup

From the repository root:

```sh
python3 -m venv .venv
.venv/bin/pip install -e "backend[dev]"
cd frontend && npm install && cd ..
```

## The API key

The variable is called `OPENROUTER_API_KEY`.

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
model's text streams in, and the answer appears on the right. This step needs the API key.
**Stop** cancels a run.

### 3. Import the sample project

1. Click **Import**, keep **Folder on this machine**, and type the full path of
   `samples/support_bot` (run `pwd` in the repository root to find the first part).
2. Click **Import**. A map appears with a yellow "best guess" banner.
3. Click a step to see its source code on the right. Arrows mean "calls". A map cannot be edited
   or run.

With an API key the steps get readable names such as "Classify the ticket" (the exact names
vary). Without one, each step is one function, named after it.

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

### 5. Make two steps runnable

1. Select the step that holds `classify_ticket`, then Ctrl-click (⌘-click on a Mac) the step that
   holds `build_reply`. The source panel shows which functions a step holds.
2. Click **Make runnable**, then **Create flow**.

You get a **new** pipeline. The map stays in the **Open…** list, unchanged. Each LLM call became a
Prompt node and an LLM node. The LLM nodes use pipelens' default model; each node's **Notes** say
which model the code used.

### 6. Wire it and run it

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
- **What is sent to the model during an import:** function names, parameter names, docstrings,
  which function calls which, and the names of the models the code calls. Source code is sent only
  if you tick **Include code snippets**.
- **The map is a best guess.** Python is dynamic, so some calls may be missing or wrong. Dashed
  arrows are uncertain.
- **Cost:** a run stops when its LLM cost passes $0.50. The limit is `settings.cost_cap_usd` in the
  flow file.
- The backend listens only on `127.0.0.1`, and checks a token and where each request comes from,
  so other web pages cannot use it. Do not make it listen on other addresses.

## What the importer can and cannot see

- It reads up to 2,000 `.py` files and 20 MB. It skips `tests/`, `.venv`, `node_modules`, `build`
  and `dist`. For a bigger project, import a sub-folder.
- It starts from entry points (a `main()`, `if __name__ == "__main__"`, project scripts, web
  routes, command line commands) and shows what they reach. If there is none, it shows every
  public function.
- It recognises calls to openai, anthropic, litellm, LangChain chat models, requests and httpx. It
  misses a client that a helper function returns, or that arrives in a parameter without a type
  hint.
- To run an imported function that needs its own packages, install them into `.venv`, or give the
  import a **Python path** (the full path of that project's `python`).

## Test

```sh
.venv/bin/pytest backend
cd frontend && npm test && npm run typecheck && npm run lint && npm run build
```

The tests need no API key.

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
| `backend/pipelens/importer/` | turns Python code into a map |
| `backend/pipelens/store/` | SQLite |
| `frontend/src/` | the React app |
| `samples/` | example flows and projects |
| `data/` | made at run time; delete it to start from nothing |
