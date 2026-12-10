"""Routes for recorded runs (plan "walkthrough, stage 2", section 4).

`POST .../recordings` is the only route that runs an imported project's code, and only with
`confirm_runs_code: true`. Everything else reads what was stored.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from pipelens.api.imports import _find, _finished_map
from pipelens.flow.schema import StepNode
from pipelens.importer.repo import ImportRepo
from pipelens.recording.format import (
    DEFAULT_TIMEOUT_S,
    MAX_TIMEOUT_S,
    MIN_TIMEOUT_S,
    Overlay,
    RecordedTour,
    Recording,
)
from pipelens.recording.overlay import build_overlay
from pipelens.recording.runner import (
    BadCommand,
    Busy,
    RecordingManager,
    RecordJob,
    check_env_names,
    child_environment,
    new_recording_id,
    now_iso,
    resolve_program,
    split_command,
)
from pipelens.recording.store import RecordingStore
from pipelens.recording.to_tour import build_recorded_tour

router = APIRouter()


class RecordingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command: str
    confirm_runs_code: bool = False
    timeout_s: int = Field(DEFAULT_TIMEOUT_S, ge=MIN_TIMEOUT_S, le=MAX_TIMEOUT_S)
    previews: bool = False
    env_names: list[str] = []


def _manager(request: Request) -> RecordingManager:
    return request.app.state.recordings


def _store(request: Request) -> RecordingStore:
    return request.app.state.recordings.store


def _one(request: Request, import_id: str, recording_id: str, events: bool = False) -> Recording:
    _find(request, import_id)
    recording = _store(request).get(import_id, recording_id, events=events)
    if recording is None:
        raise HTTPException(404, "No such recording.")
    return recording


@router.post("/imports/{import_id}/recordings", status_code=201, response_model=Recording)
async def start_recording(import_id: str, body: RecordingRequest, request: Request) -> Recording:
    """Run the project once with the given command and record its calls. Runs project code."""
    if not body.confirm_runs_code:
        raise HTTPException(
            422, "Recording runs the project's own code without a sandbox. Confirm it with 'confirm_runs_code: true'."
        )
    try:
        words = split_command(body.command)
        env_names = check_env_names(body.env_names)
    except BadCommand as exc:
        raise HTTPException(422, str(exc)) from None
    record = _find(request, import_id)
    language = "python"  # only Python is recorded in this stage: the map needs a Python step
    if record.flow is not None and not any(
        isinstance(n, StepNode) and n.settings.language == "python" for n in record.flow.nodes
    ):
        raise HTTPException(422, "Only Python projects can be recorded.")
    _finished_map(request, import_id)
    graph = ImportRepo(request.app.state.settings.db_path).get_facts(import_id)
    manager = _manager(request)
    try:
        manager.check_free(import_id)
    except Busy as exc:
        raise HTTPException(409, str(exc)) from None
    recording = Recording(
        id=new_recording_id(),
        import_id=import_id,
        language=language,
        command=body.command,
        env_names=env_names,
        previews=body.previews,
        status="running",
        exit_code=None,
        started_at=now_iso(),
        duration_ms=None,
        event_count=0,
        dropped=0,
        note=None,
        stderr_tail=None,
        events=[],
    )
    argv = resolve_program(words, record.python_path, child_environment(["PATH"]))
    job = RecordJob(
        recording=recording,
        argv=argv,
        root=Path(record.project_root),
        timeout_s=body.timeout_s,
        events_dir=manager.store.events_dir(recording.id),
        graph=graph,
    )
    try:
        return manager.start(job)
    except Busy as exc:
        raise HTTPException(409, str(exc)) from None


@router.get("/imports/{import_id}/recordings", response_model=list[Recording])
def list_recordings(import_id: str, request: Request) -> list[Recording]:
    """Newest first, without events."""
    _find(request, import_id)
    return _store(request).list(import_id)


@router.get("/imports/{import_id}/recordings/{recording_id}", response_model=Recording)
def get_recording(import_id: str, recording_id: str, request: Request, events: bool = Query(False)) -> Recording:
    return _one(request, import_id, recording_id, events)


@router.post("/imports/{import_id}/recordings/{recording_id}/stop", response_model=Recording)
async def stop_recording(import_id: str, recording_id: str, request: Request) -> Recording:
    """Stop a running recording; it keeps the events it had. A recording that has ended is returned as it is."""
    _one(request, import_id, recording_id)
    await _manager(request).stop(recording_id)
    return _one(request, import_id, recording_id)


@router.delete("/imports/{import_id}/recordings/{recording_id}", status_code=204)
def delete_recording(import_id: str, recording_id: str, request: Request) -> Response:
    recording = _one(request, import_id, recording_id)
    if recording.status == "running":
        raise HTTPException(409, "The recording is still running. Stop it first.")
    _store(request).delete(recording_id)
    return Response(status_code=204)


def _ended(request: Request, import_id: str, recording_id: str) -> Recording:
    recording = _one(request, import_id, recording_id, events=True)
    if recording.status == "running":
        raise HTTPException(409, "The recording is still running.")
    return recording


@router.get("/imports/{import_id}/recordings/{recording_id}/tour", response_model=RecordedTour)
def get_recorded_tour(import_id: str, recording_id: str, request: Request) -> RecordedTour:
    """The recording as a tour for the player. Built on each request from the stored file."""
    recording = _ended(request, import_id, recording_id)
    flow, graph = _finished_map(request, import_id)
    return build_recorded_tour(recording, graph, flow)


@router.get("/imports/{import_id}/recordings/{recording_id}/overlay", response_model=Overlay)
def get_overlay(import_id: str, recording_id: str, request: Request) -> Overlay:
    """Used, unused and missed arrows of the map, from the recording."""
    recording = _ended(request, import_id, recording_id)
    flow, graph = _finished_map(request, import_id)
    return build_overlay(recording, graph, flow)
