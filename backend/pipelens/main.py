"""FastAPI app entry point.

Run (from repo root):
    .venv/bin/uvicorn pipelens.main:app --app-dir backend --host 127.0.0.1 --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from pipelens import __version__
from pipelens.api.architecture import router as architecture_router
from pipelens.api.collections import router as collections_router
from pipelens.api.examples import router as examples_router
from pipelens.api.flows import router as flows_router
from pipelens.api.health import router as health_router
from pipelens.api.imports import router as imports_router
from pipelens.api.recordings import router as recordings_router
from pipelens.api.runs import router as runs_router
from pipelens.api.schema import router as schema_router
from pipelens.api.ws import router as ws_router
from pipelens.config import Settings, llm_provider
from pipelens.importer.repo import ImportRepo
from pipelens.recording.runner import RecordingManager
from pipelens.recording.store import RecordingStore
from pipelens.runner.manager import RunManager
from pipelens.security import SecurityMiddleware, load_or_create_token
from pipelens.store.db import Store
from pipelens.store.lock import ServerLock


@asynccontextmanager
async def lifespan(app: FastAPI):
    lock = ServerLock(app.state.settings.data_dir / "server.lock")
    if lock.acquire():  # else another server is using this data dir: leave its work alone
        app.state.store.fail_stale_runs()
        ImportRepo(app.state.settings.db_path).fail_stale()
        app.state.recordings.store.fail_stale()
    yield
    await app.state.recordings.shutdown()  # kills every running recording; each keeps what it had
    await app.state.runs.shutdown()
    app.state.store.close()
    lock.release()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    llm_provider()  # an unknown PIPELENS_LLM_PROVIDER stops the server at startup
    settings.ensure_dirs()
    app = FastAPI(title="pipelens", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.store = Store(settings.db_path)
    app.state.runs = RunManager(app.state.store, settings)
    app.state.recordings = RecordingManager(RecordingStore(settings.db_path, settings.recordings_dir))
    token = load_or_create_token(settings.token_path)
    app.add_middleware(SecurityMiddleware, token=token, ui_origins=settings.ui_origins)
    app.include_router(health_router, prefix="/api")
    app.include_router(schema_router, prefix="/api")
    # Track routers are added below, one line each (runner: flows/runs/ws/collections; importer: imports).
    app.include_router(flows_router, prefix="/api")
    app.include_router(runs_router, prefix="/api")
    app.include_router(ws_router, prefix="/api")
    app.include_router(collections_router, prefix="/api")
    app.include_router(imports_router, prefix="/api")
    app.include_router(architecture_router, prefix="/api")
    app.include_router(recordings_router, prefix="/api")
    app.include_router(examples_router, prefix="/api")
    return app


app = create_app()
