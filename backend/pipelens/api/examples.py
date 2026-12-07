"""The example flows in samples/flows/, for "Open example" in the UI.

A name is only ever looked up among the files that are there. It is never used
to build a path, so no request can reach another file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from pipelens.config import REPO_ROOT
from pipelens.flow.migrate import load_flow
from pipelens.flow.schema import Flow

EXAMPLES_DIR = REPO_ROOT / "samples" / "flows"
router = APIRouter()


class ExampleInfo(BaseModel):
    name: str
    title: str
    description: str
    mode: Literal["pipeline", "map"]


def _example_files() -> dict[str, Path]:
    """Example name (the file name without .json) -> file."""
    return {path.stem: path for path in sorted(EXAMPLES_DIR.glob("*.json"))}


def _load(path: Path) -> Flow:
    return load_flow(json.loads(path.read_text(encoding="utf-8")))


@router.get("/examples")
def list_examples() -> list[ExampleInfo]:
    flows = {name: _load(path) for name, path in _example_files().items()}
    return [
        ExampleInfo(name=name, title=flow.name, description=flow.description, mode=flow.meta.mode)
        for name, flow in flows.items()
    ]


@router.get("/examples/{name}")
def get_example(name: str) -> Flow:
    path = _example_files().get(name)
    if path is None:
        raise HTTPException(404, f"No example named '{name}'.")
    return _load(path)
