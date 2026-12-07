# pipelens

Build LLM pipelines on a canvas, or import a Python project and see its logic flow. See [PLAN.md](PLAN.md).

## Setup

```sh
python3 -m venv .venv
.venv/bin/pip install -e "backend[dev]"
cd frontend && npm install
```

## Run (two terminals)

```sh
.venv/bin/uvicorn pipelens.main:app --app-dir backend --host 127.0.0.1 --port 8000
cd frontend && npm run dev        # http://localhost:5173
```

## Test

```sh
.venv/bin/pytest backend
cd frontend && npm test && npm run typecheck
```

## The flow format

`backend/pipelens/flow/schema.py` is the single source of truth. After changing it:

```sh
.venv/bin/python -m pipelens.flow.export     # writes schema/*.json
cd frontend && npm run gen:types             # writes src/flow/types.gen.ts
```

Tests on both sides fail if either generated file is out of date.
