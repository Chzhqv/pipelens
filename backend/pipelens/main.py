"""FastAPI app entry point.

Run (from repo root):
    .venv/bin/uvicorn pipelens.main:app --app-dir backend --host 127.0.0.1 --port 8000
"""

from fastapi import FastAPI

from pipelens import __version__
from pipelens.api.health import router as health_router
from pipelens.api.schema import router as schema_router


def create_app() -> FastAPI:
    app = FastAPI(title="pipelens", version=__version__)
    app.include_router(health_router, prefix="/api")
    app.include_router(schema_router, prefix="/api")
    return app


app = create_app()
