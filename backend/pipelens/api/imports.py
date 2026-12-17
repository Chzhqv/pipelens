"""Routes for importing a Python project."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from pipelens.config import Settings, type_check_enabled
from pipelens.flow.schema import Flow, StepNode
from pipelens.importer.facts import FactGraph
from pipelens.importer.fetch import FetchError, check_folder, is_git_url
from pipelens.importer.make_runnable import NotRunnable, UnknownSteps, make_runnable
from pipelens.importer.name import LlmComplete
from pipelens.importer.pipeline import import_project, new_import_id
from pipelens.importer.repo import ImportRecord, ImportRepo, ImportStatus
from pipelens.importer.source import OutsideProject, read_lines, resolve_inside
from pipelens.importer.tour import Tour, TourStart, UnknownStart, UnknownTask, build_tour, list_starts
from pipelens.store.db import Store

MAX_SOURCE_LINES = 2_000
log = logging.getLogger(__name__)
router = APIRouter()


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str | None = None
    git_url: str | None = None
    include_snippets: bool = False
    python_path: str | None = None

    @model_validator(mode="after")
    def one_source(self) -> "ImportRequest":
        if bool(self.path) == bool(self.git_url):
            raise ValueError("Give exactly one of 'path' or 'git_url'.")
        return self


class MakeRunnableRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_ids: list[str] = Field(min_length=1)


class ImportCreated(BaseModel):
    import_id: str


class ImportView(BaseModel):
    id: str
    status: ImportStatus
    source: str
    warnings: list[str]
    no_entry_points: bool
    flow: Flow | None
    error: str | None
    language: str | None = Field(
        default=None,
        description="The map's language when it is not only Python: 'mixed' (Python and others), 'typescript' "
        "(also with some JavaScript), 'javascript', 'rust', ..., or several joined by '+' (e.g. 'rust+typescript'). Left out for Python maps (as in answers from before other languages) and unfinished imports.",
    )

    recordable: list[str] | None = Field(
        default=None,
        description="The languages of this map that can be recorded: 'python', 'node' (TypeScript/JavaScript), "
        "'rust'. Left out for a Python-only map (then it is ['python']) and for an import that is not done.",
    )

    @model_serializer(mode="wrap")
    def _leave_out_python(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        if data.get("language") is None:
            data.pop("language", None)
        if data.get("recordable") is None:
            data.pop("recordable", None)
        return data


class ImportListItem(BaseModel):
    """One import in the list of projects."""

    id: str
    name: str = Field(description="The last part of the folder or the repository's name.")
    source: str
    status: ImportStatus
    created_at: str | None
    error: str | None
    has_graph: bool = Field(description="False for an import without whole-project facts: `/graph` answers 409.")
    functions: int = Field(description="0 when not known.")
    files: int = Field(description="0 when not known.")
    languages: list[str]
    recordings: int


def map_language(flow: Flow | None) -> str | None:
    """None for a Python-only map (steps of older imports count as Python). Else: 'mixed' for Python with
    other languages; the one language ('typescript' also with some JavaScript); or several joined by '+'."""
    if flow is None:
        return None
    found = {node.settings.language for node in flow.nodes if isinstance(node, StepNode)}
    if found <= {"python"}:
        return None
    if "python" in found:
        return "mixed"
    if found == {"typescript", "javascript"}:  # JavaScript files in a TypeScript project
        return "typescript"
    return "+".join(sorted(found))


class SourceView(BaseModel):
    file: str
    start: int
    end: int
    lines: list[str]


@router.post("/imports", status_code=202, response_model=ImportCreated)
def create_import(body: ImportRequest, request: Request, background: BackgroundTasks) -> ImportCreated:
    settings: Settings = request.app.state.settings
    import_id = new_import_id()
    if body.git_url:
        source, root = _check_git_url(body.git_url), settings.imports_dir / import_id / "src"
    else:
        try:
            root = check_folder(body.path)
        except FetchError as exc:
            raise HTTPException(422, str(exc)) from None
        source = str(root)
    record = ImportRecord(
        id=import_id,
        status="pending",
        source=source,
        project_root=str(root.resolve()),
        include_snippets=body.include_snippets,
        python_path=_check_python(body.python_path),
    )
    repo = ImportRepo(settings.db_path)
    repo.create(record)
    # Tests set app.state.import_llm to a fake. None means the real model.
    llm = getattr(request.app.state, "import_llm", None)
    background.add_task(run_import_job, repo, request.app.state.store, record, settings.imports_dir, llm)
    return ImportCreated(import_id=import_id)


def _check_git_url(git_url: str) -> str:
    if not is_git_url(git_url):
        raise HTTPException(
            422, f"'{git_url}' is not a git URL. Use one like https://github.com/owner/repo or git@host:owner/repo."
        )
    return git_url


def _check_python(python_path: str | None) -> str | None:
    """An absolute path to a file, or None. Symlinks stay: a venv's python is one."""
    if not python_path:
        return None
    path = Path(python_path).expanduser()
    if not path.is_absolute() or not path.is_file():
        raise HTTPException(422, f"'python_path' must be the full path of a Python executable: {python_path}")
    return str(path)


async def run_import_job(
    repo: ImportRepo, store: Store, record: ImportRecord, imports_dir: Path, llm: LlmComplete | None
) -> None:
    """The background task. Every outcome ends up in the record.

    A finished map is also saved with the other flows, so it can be reopened.
    """
    try:
        result = await import_project(
            record.source,
            imports_dir,
            record.id,
            include_snippets=record.include_snippets,
            python_path=record.python_path,
            types=type_check_enabled(),
            llm=llm,
            on_status=lambda status: repo.set_status(record.id, status),
        )
        store.create_flow(result.flow.model_dump(mode="json"))  # before "done", so it can be opened at once
        repo.finish(record.id, result.flow, result.graph, [str(w) for w in result.warnings], result.project_facts)
    except FetchError as exc:
        repo.fail(record.id, str(exc))
    except Exception as exc:
        log.exception("Import %s failed", record.id)
        message = f"Import failed unexpectedly ({type(exc).__name__}: {exc}). The server log has the details."
        repo.fail(record.id, message)


def shown_source(source: str) -> str:
    """The source as answers show it: a git URL without the user name and password typed in it.

    `ssh://git@host/...` keeps its user name: it is no secret and the URL does not work without it."""
    if not is_git_url(source):
        return source
    if source.lower().startswith("ssh://"):
        return re.sub(r"^(ssh://[^/:@]*):[^/]*@", r"\1@", source, flags=re.IGNORECASE)
    return re.sub(r"://[^/]*@", "://", source, count=1)


def source_name(source: str) -> str:
    """'my_app' for '/code/my_app', 'repo' for 'https://host/owner/repo.git' and 'git@host:repo'."""
    name = source.rstrip("/").rsplit("/", 1)[-1]
    if is_git_url(source):
        name = name.rsplit(":", 1)[-1].removesuffix(".git")
    return name or source


@router.get("/imports", response_model=list[ImportListItem])
def list_imports(request: Request) -> list[ImportListItem]:
    """Every import, newest first. Reads only small stored columns, so it stays quick with many large imports."""
    repo = ImportRepo(request.app.state.settings.db_path)
    recordings, file_of = repo.recording_ids(), request.app.state.recordings.store.file_of
    return [
        ImportListItem(
            **row.model_dump(exclude={"summary", "source"}),
            **row.summary.model_dump(),
            name=source_name(shown_source(row.source)),
            source=shown_source(row.source),
            # A recording whose file is gone is not listed, so it is not counted.
            recordings=sum(file_of(recording_id).is_file() for recording_id in recordings.get(row.id, [])),
        )
        for row in repo.list()
    ]


def _find(request: Request, import_id: str) -> ImportRecord:
    record = ImportRepo(request.app.state.settings.db_path).get(import_id)
    if record is None:
        raise HTTPException(404, "No such import.")
    return record


@router.get("/imports/{import_id}", response_model=ImportView)
def get_import(import_id: str, request: Request) -> ImportView:
    record = _find(request, import_id)
    from pipelens.api.recordings import recordable

    fields = set(ImportView.model_fields) - {"source", "language", "recordable"}
    language = map_language(record.flow)
    return ImportView(
        **record.model_dump(include=fields),
        source=shown_source(record.source),
        language=language,
        recordable=recordable(record.flow) if record.status == "done" and language is not None else None,
    )


@router.get("/imports/{import_id}/source", response_model=SourceView)
def get_source(
    import_id: str,
    request: Request,
    file: str,
    start: int = Query(1, ge=1),
    end: int | None = Query(None, ge=1),
) -> SourceView:
    """Lines `start`..`end` (inclusive) of a Python file inside the imported project."""
    record = _find(request, import_id)
    if end is not None and end < start:
        raise HTTPException(422, "'end' is before 'start'.")
    try:
        path = resolve_inside(Path(record.project_root), file)
        lines = read_lines(path)
    except OutsideProject as exc:
        raise HTTPException(400, str(exc)) from None
    except OSError:
        raise HTTPException(404, "No such file in this project.") from None
    last = min(end or len(lines), len(lines), start + MAX_SOURCE_LINES - 1)
    return SourceView(file=file, start=start, end=last, lines=lines[start - 1 : last])


def _finished_map(request: Request, import_id: str) -> tuple[Flow, FactGraph]:
    """The map and its facts, or 404 / 409. Imports from before the walkthrough work too."""
    record = _find(request, import_id)
    graph = ImportRepo(request.app.state.settings.db_path).get_facts(import_id)
    if record.status != "done" or record.flow is None or graph is None:
        raise HTTPException(409, "This import has no finished map.")
    return record.flow, graph


@router.get("/imports/{import_id}/tour/starts", response_model=list[TourStart])
def get_tour_starts(import_id: str, request: Request) -> list[TourStart]:
    """Where a walkthrough can start: entry points first, then every other function."""
    flow, graph = _finished_map(request, import_id)
    return list_starts(graph, flow)


@router.get("/imports/{import_id}/tour", response_model=Tour)
def get_tour(
    import_id: str,
    request: Request,
    start: str = Query(min_length=1),
    task: str | None = Query(default=None, description="Id of one of the start's tasks: show only that one."),
) -> Tour:
    """The walkthrough from one function, or of one of its tasks.

    Built from the stored facts on each request; nothing is run or saved."""
    flow, graph = _finished_map(request, import_id)
    try:
        return build_tour(graph, flow, start, task)
    except (UnknownStart, UnknownTask) as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/imports/{import_id}/make-runnable", status_code=201, response_model=Flow)
def make_runnable_flow(import_id: str, body: MakeRunnableRequest, request: Request) -> Flow:
    """Create and save a new pipeline from some steps of the map. The map is not changed."""
    record = _find(request, import_id)
    graph = ImportRepo(request.app.state.settings.db_path).get_facts(import_id)
    if record.status != "done" or record.flow is None or graph is None:
        raise HTTPException(409, "This import has no finished map.")
    try:
        flow = make_runnable(record.flow, graph, body.step_ids)
    except (UnknownSteps, NotRunnable) as exc:
        raise HTTPException(422, str(exc)) from None
    request.app.state.store.create_flow(flow.model_dump(mode="json"))
    return flow
