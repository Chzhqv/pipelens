"""FastAPI app entry point.

Run (from repo root):
    .venv/bin/uvicorn pipelens.main:app --app-dir backend --host 127.0.0.1 --port 8000
"""

from fastapi import FastAPI

from pipelens import __version__
from pipelens.api.health import router as health_router
from pipelens.api.imports import router as imports_router
from pipelens.api.schema import router as schema_router
from pipelens.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_dirs()
    app = FastAPI(title="pipelens", version=__version__)
    app.state.settings = settings
    app.include_router(health_router, prefix="/api")
    app.include_router(schema_router, prefix="/api")
    # Track routers are added below, one line each (runner: flows/runs/ws/collections; importer: imports).
    app.include_router(imports_router, prefix="/api")
    return app


app = create_app()
