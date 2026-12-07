from fastapi import APIRouter

from pipelens import __version__
from pipelens.flow.schema import SCHEMA_VERSION

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__, "schema_version": SCHEMA_VERSION}
