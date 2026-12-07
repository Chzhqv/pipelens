"""Document collections for the retriever node: one JSON file per collection."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

NAME = re.compile(r"[A-Za-z0-9_\-][A-Za-z0-9_.\-]{0,63}")


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    text: str
    meta: dict[str, Any] = Field(default_factory=dict)


def is_valid_name(name: str) -> bool:
    """Names become file names, so only safe characters are allowed."""
    return NAME.fullmatch(name) is not None


def save_collection(folder: Path, name: str, documents: list[Document]) -> int:
    """Create or replace a collection. Returns the number of documents."""
    if not is_valid_name(name):
        raise ValueError(f"Bad collection name: {name!r}")
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / f"{name}.json.tmp"
    temp.write_text(json.dumps({"documents": [d.model_dump() for d in documents]}))
    temp.replace(folder / f"{name}.json")
    return len(documents)


def load_collection(folder: Path, name: str) -> list[Document] | None:
    """The documents, or None if there is no collection with that name."""
    path = folder / f"{name}.json"
    if not is_valid_name(name) or not path.is_file():
        return None
    return [Document.model_validate(d) for d in json.loads(path.read_text())["documents"]]


def list_collections(folder: Path) -> list[dict[str, Any]]:
    result = []
    for path in sorted(folder.glob("*.json")):
        documents = load_collection(folder, path.stem)
        if documents is not None:
            result.append({"name": path.stem, "count": len(documents)})
    return result
