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
    DEFAULT_BUILD_TIME_S,
    DEFAULT_TIMEOUT_S,
    MAX_BUILD_TIME_S,
    MAX_TIMEOUT_S,
    MIN_BUILD_TIME_S,
    MIN_TIMEOUT_S,
    LiveEvents,
    Overlay,
    RecordedEvent,
    RecordedTour,
    Recorder,
    Recording,
)
from pipelens.recording import node as node_recorder
from pipelens.recording.live import BadCursor, events_after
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
    language: Recorder | None = None
    # Rust only
    build_args: list[str] | None = None
    build_time_limit_s: int | None = Field(None, ge=MIN_BUILD_TIME_S, le=MAX_BUILD_TIME_S)
    allow_network: bool | None = None
    bin: str | None = None


RECORDER_OF = {"python": "python", "typescript": "node", "javascript": "node", "rust": "rust"}
LANGUAGE_NAMES = {"python": "Python", "node": "TypeScript/JavaScript", "rust": "Rust"}


def recordable(flow) -> list[str]:
    """The recorders this map can use: 'python', 'node', 'rust' (sorted)."""
    if flow is None:
        return []
    found = {RECORDER_OF.get(n.settings.language) for n in flow.nodes if isinstance(n, StepNode)}
    return sorted(found - {None})


def choose_language(flow, asked: str | None) -> str:
    """The recorder to use, or an HTTPException saying why there is none. Old maps without a flow are Python."""
    can = recordable(flow) if flow is not None else ["python"]
    if not can:
        raise HTTPException(422, "This map has no Python, TypeScript/JavaScript or Rust code to record.")
    if asked is None:
        if len(can) > 1:
            raise HTTPException(
                422, f"This map has more than one language. Choose which to record: {' or '.join(can)}."
            )
        return can[0]
    if asked not in can:
        raise HTTPException(422, f"This map has no {LANGUAGE_NAMES[asked]} code to record.")
    return asked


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
    record = _find(request, import_id)
    language = choose_language(record.flow, body.language)
    rust_fields = [name for name in ("build_args", "build_time_limit_s", "allow_network", "bin")
                   if getattr(body, name) is not None]
    if language != "rust" and rust_fields:
        raise HTTPException(422, f"{', '.join(rust_fields)}: only for Rust recordings.")
    try:
        words = split_command(body.command) if language != "rust" or body.command.strip() else []
        env_names = check_env_names(body.env_names)
        if language == "node":
            node_recorder.check_words(words)
    except BadCommand as exc:
        raise HTTPException(422, str(exc)) from None
    _finished_map(request, import_id)
    repo = ImportRepo(request.app.state.settings.db_path)
    graph = repo.get_facts(import_id)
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
    job = RecordJob(
        recording=recording,
        argv=[],
        root=Path(record.project_root),
        timeout_s=body.timeout_s,
        events_dir=manager.store.events_dir(recording.id),
        graph=graph,
        known=repo.get_project_facts(import_id),
    )
    base_env = child_environment(["PATH", *env_names])
    try:
        if language == "python":
            job.argv = resolve_program(words, record.python_path, child_environment(["PATH"]))
        elif language == "node":
            job.argv = node_recorder.resolve_node(words, base_env)
            version = await node_recorder.node_version(job.argv[0], child_environment(env_names))
            job.prepare = node_recorder.make_prepare(version, graph)
        else:
            try:
                from pipelens.recording import rust_build
            except ImportError:  # until the Rust recorder lands (stage 4 step R1, part 2)
                raise HTTPException(422, "Rust recordings are not available yet.") from None
            rust_build.plan(job, body, words, request.app.state.settings)
    except BadCommand as exc:
        raise HTTPException(422, str(exc)) from None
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
    if recording.status in ("running", "building"):
        raise HTTPException(409, "The recording is still running. Stop it first.")
    _store(request).delete(recording_id)
    _manager(request).forget(recording_id)
    return Response(status_code=204)


@router.get("/imports/{import_id}/recordings/{recording_id}/events", response_model=LiveEvents)
def get_events(import_id: str, recording_id: str, request: Request, after: str | None = Query(None)) -> LiveEvents:
    """The calls, returns and errors after a cursor, about 2,000 at a time, also while the program runs.

    While it runs, and to the end for who started then, this is the live view: every call is an event of its
    own (repeats are not joined), the numbers `n`, `call` and `parent` are not those of the stored recording,
    the order between threads and processes can differ a little, and it ends after 100,000 events. The live
    view is for looking; the stored recording is the record. Without a cursor, a recording that has ended
    gives its stored events."""
    recording = _one(request, import_id, recording_id)  # before the events, so an ended status means "that was all"

    def stored() -> list[RecordedEvent]:
        whole = _store(request).get(import_id, recording_id, events=True)
        return whole.events if whole is not None else []

    try:
        return events_after(recording, _manager(request).live_view(recording_id), stored, after)
    except BadCursor as exc:
        raise HTTPException(422, str(exc)) from None


def _ended(request: Request, import_id: str, recording_id: str) -> Recording:
    recording = _one(request, import_id, recording_id, events=True)
    if recording.status in ("running", "building"):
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
