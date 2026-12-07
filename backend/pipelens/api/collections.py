"""Document collections for the retriever node (PLAN.md section 3.7)."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from pipelens.store import collections

router = APIRouter()


class CollectionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documents: list[collections.Document]


@router.get("/collections")
def list_collections(request: Request) -> list[dict[str, Any]]:
    return collections.list_collections(request.app.state.settings.collections_dir)


@router.put("/collections/{name}")
def put_collection(name: str, body: CollectionBody, request: Request) -> dict[str, Any]:
    if not collections.is_valid_name(name):
        raise HTTPException(422, "Collection names may use letters, digits, '_', '-' and '.' (max 64).")
    count = collections.save_collection(request.app.state.settings.collections_dir, name, body.documents)
    return {"name": name, "count": count}
