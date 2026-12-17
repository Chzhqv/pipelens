"""Routes for the architecture map of an import: read it, keep the person's edits, and the whole project as a graph."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from pipelens.api.imports import shown_source
from pipelens.architecture.build import build_architecture
from pipelens.architecture.edits import project_key
from pipelens.architecture.graph import ProjectGraph, build_project_graph
from pipelens.architecture.models import Architecture, Edit, EditList
from pipelens.importer.facts import ProjectFacts
from pipelens.importer.repo import ImportRepo
from pydantic import TypeAdapter

router = APIRouter()
_EDITS = TypeAdapter(list[Edit])


def _facts(request: Request, import_id: str) -> tuple[ProjectFacts, str]:
    """The whole-project facts and the import's source, or 404 / 409."""
    repo = ImportRepo(request.app.state.settings.db_path)
    record = repo.get(import_id)
    if record is None:
        raise HTTPException(404, "No such import.")
    if record.status != "done":
        raise HTTPException(409, "This import has no finished map.")
    facts = repo.get_project_facts(import_id)
    if facts is None:
        raise HTTPException(
            409, "This import was made before whole-project facts were stored. Import the project again."
        )
    return facts, record.source


def _view(request: Request, facts: ProjectFacts, source: str) -> Architecture:
    stored = request.app.state.store.get_architecture_edits(project_key(source))
    return build_architecture(facts, _EDITS.validate_python(stored))


@router.get("/imports/{import_id}/architecture", response_model=Architecture)
def get_architecture(import_id: str, request: Request) -> Architecture:
    """The parts of the project, the links between them and the person's edits applied on top."""
    facts, source = _facts(request, import_id)
    return _view(request, facts, source)


@router.get("/imports/{import_id}/graph", response_model=ProjectGraph)
def get_graph(import_id: str, request: Request) -> ProjectGraph:
    """Every file, function and call of the project, with its parts. Built from what is stored; nothing is run."""
    facts, source = _facts(request, import_id)
    return build_project_graph(import_id, shown_source(source), facts, _view(request, facts, source))


@router.put("/imports/{import_id}/architecture/edits", response_model=Architecture)
def put_edits(import_id: str, body: EditList, request: Request) -> Architecture:
    """Replace the whole list of edits. They belong to the project, so a new import of it keeps them."""
    facts, source = _facts(request, import_id)
    request.app.state.store.set_architecture_edits(project_key(source), [e.model_dump(mode="json") for e in body.edits])
    return _view(request, facts, source)


@router.delete("/imports/{import_id}/architecture/edits", response_model=Architecture)
def delete_edits(import_id: str, request: Request) -> Architecture:
    """Undo all edits."""
    facts, source = _facts(request, import_id)
    request.app.state.store.set_architecture_edits(project_key(source), [])
    return _view(request, facts, source)
