"""Record a run, parent side (plan "walkthrough, stage 2", section 3).

The user's command is split into words (no shell) and started in its own process group, in the
project root, with a small base environment plus the variables the user named, and with the hook
folder on PYTHONPATH. On the end, a time limit, Stop or server shutdown the whole group is killed
and waited for. The events the child wrote are then read, cut to the limits, folded (repeats),
matched to fact ids (`raw.py`) and stored. While the program runs, `live.py` reads the same files.
"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
import shlex
import shutil
import signal
import sys
import time
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from pipelens.importer.facts import FactGraph, ProjectFacts
from pipelens.importer.fetch import SKIP_DIRS
from pipelens.recording.format import (
    MAX_DEPTH,
    MAX_EVENTS,
    Recording,
    RecordingStatus,
)
from pipelens.recording.live import LiveView
from pipelens.recording.mask import mask
from pipelens.recording.raw import build_events, external_calls, read_raw
from pipelens.runner.executors.code import child_environment  # noqa: F401  (also used by the API)

HOOK_DIR = Path(__file__).resolve().parent / "python_hook"
CHILD_MAX_EVENTS = 200_000  # raw lines one process may write; folding repeats happens later
STDERR_KEEP = 64_000
STDERR_LINES = 20
STDERR_CHARS = 4_000
CLEANUP_S = 2
MAX_RUNNING = 2
KEPT_VIEWS = 2  # live views of ended runs, for those still reading them
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PYTHON_WORDS = ("python", "python3")


class BadCommand(ValueError):
    """The command or the variable names cannot be used. The message is shown to the user."""


def new_recording_id() -> str:
    return f"rec_{secrets.token_hex(6)}"


def split_command(command: str) -> list[str]:
    """Words, split the way a shell would; no shell is used to run them."""
    try:
        words = shlex.split(command)
    except ValueError as exc:
        raise BadCommand(f"The command cannot be split into words: {exc}.") from None
    if not words:
        raise BadCommand("The command is empty.")
    return words


def check_env_names(names: list[str]) -> list[str]:
    for name in names:
        if not ENV_NAME.match(name):
            raise BadCommand(f"'{name}' is not a valid environment variable name.")
        if name.startswith("PIPELENS_REC_"):
            raise BadCommand(f"'{name}' is used by the recorder itself.")
    return list(dict.fromkeys(names))


def resolve_program(words: list[str], python_path: str | None, env: dict[str, str]) -> list[str]:
    """'python' / 'python3' as the first word means the import's Python, else the one on PATH, else ours."""
    if words[0] not in PYTHON_WORDS:
        return words
    program = python_path or shutil.which(words[0], path=env.get("PATH")) or sys.executable
    return [program, *words[1:]]


def child_env(env_names: list[str], events_dir: Path, root: Path, previews: bool, *, max_depth: int,
              child_max_events: int, t0_ns: int, language: str = "python",
              extra: dict[str, str] | None = None) -> dict[str, str]:
    """Base variables + the named ones + the recorder's own. Never the server's whole environment.

    `extra` holds the language recorder's own variables; NODE_OPTIONS there goes before the user's."""
    env = child_environment(env_names)
    if language == "python":
        env["PYTHONPATH"] = os.pathsep.join(p for p in (str(HOOK_DIR), env.get("PYTHONPATH", "")) if p)
        env["PYTHONDONTWRITEBYTECODE"] = "1"  # do not leave __pycache__ folders in the project
    for name, value in (extra or {}).items():
        if name == "NODE_OPTIONS" and env.get(name):
            value = f"{value} {env[name]}"
        env[name] = value
    env.update(
        PIPELENS_REC_DIR=str(events_dir),
        PIPELENS_REC_ROOT=str(root),
        PIPELENS_REC_SKIP=",".join(sorted(SKIP_DIRS)),
        PIPELENS_REC_MAX=str(child_max_events),
        PIPELENS_REC_DEPTH=str(max_depth),
        PIPELENS_REC_T0=str(t0_ns),
        PIPELENS_REC_MASK=",".join(name for name in env_names if name in env),
    )
    if previews:
        env["PIPELENS_REC_PREVIEWS"] = "1"
    return env


@dataclass
class RecordJob:
    """Everything one recording needs. `recording` is the stored record with status 'running'."""

    recording: Recording
    argv: list[str]
    root: Path
    timeout_s: float
    events_dir: Path
    graph: FactGraph | None = None
    known: FactGraph | ProjectFacts | None = None
    """Where recorded calls get their function ids: the whole project. Without it, only the functions on the step map."""
    max_events: int = MAX_EVENTS
    max_depth: int = MAX_DEPTH
    child_max_events: int = CHILD_MAX_EVENTS
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    stop_reason: str = "user"  # or "shutdown"
    # stage 4: Node and Rust prepare the run first (offset table, build) and add their own variables
    prepare: Callable[["RecordJob"], Awaitable[None]] | None = None
    extra_env: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    on_update: Callable[[Recording], None] | None = None  # called when the stored record changes (building -> running)
    live: LiveView = field(init=False)

    def __post_init__(self) -> None:
        self.live = LiveView(self.events_dir, self.known or self.graph)


class PrepareFailed(Exception):
    """The run cannot start (e.g. the build failed). `update` holds the fields of the final record."""

    def __init__(self, update: dict[str, Any]):
        super().__init__(update.get("note"))
        self.update = update


async def run_recording(job: RecordJob) -> Recording:
    """Run the command once and return the finished recording (never raises for the program's faults)."""
    job.events_dir.mkdir(parents=True, exist_ok=True)
    if job.prepare is not None:
        try:
            await job.prepare(job)
        except PrepareFailed as exc:
            _remove(job.events_dir)
            job.recording = job.recording.model_copy(update={"warnings": list(job.warnings), **exc.update})
            return job.recording
        if job.recording.status != "running":
            job.recording = job.recording.model_copy(update={"status": "running"})
            if job.on_update is not None:
                job.on_update(job.recording)
    recording = job.recording
    t0_ns = time.time_ns()
    env = child_env(
        recording.env_names, job.events_dir, job.root, recording.previews,
        max_depth=job.max_depth, child_max_events=job.child_max_events, t0_ns=t0_ns,
        language=recording.language, extra=job.extra_env,
    )
    secrets_ = [env[name] for name in recording.env_names if name in env]
    start = time.monotonic()
    try:
        process = await asyncio.create_subprocess_exec(
            *job.argv,
            cwd=job.root,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,  # its own process group, killed as a whole
            env=env,
        )
    except OSError as exc:
        _remove(job.events_dir)
        return recording.model_copy(
            update={
                "status": "failed",
                "duration_ms": 0,
                "note": mask(f"Could not start the command: {exc.strerror or exc} ({job.argv[0]}).", secrets_),
                "warnings": list(job.warnings),
            }
        )
    del env
    job.live.root_pid = process.pid
    stderr = bytearray()
    reader = asyncio.create_task(_read_tail(process.stderr, stderr))
    waiter = asyncio.create_task(process.wait())
    stopper = asyncio.create_task(job.stop.wait())
    ended: str = "finished"
    try:
        done, _ = await asyncio.wait({waiter, stopper}, timeout=job.timeout_s, return_when=asyncio.FIRST_COMPLETED)
        if waiter not in done:
            ended = "stopped" if stopper in done else "timeout"
    except asyncio.CancelledError:
        ended = "stopped"
        job.stop_reason = "shutdown"
        raise
    finally:
        duration_ms = int((time.monotonic() - start) * 1000)
        _kill_group(process.pid)
        stopper.cancel()
        with suppress(TimeoutError, asyncio.CancelledError):
            async with asyncio.timeout(CLEANUP_S):
                await waiter
                await reader
        reader.cancel()
        finished = _finish(job, ended, process.pid, process.returncode, duration_ms, bytes(stderr), secrets_)
        job.recording = finished
    return finished


def _finish(job: RecordJob, ended: str, pid: int, exit_code: int | None, duration_ms: int, stderr: bytes,
            secrets_: list[str]) -> Recording:
    raw = read_raw(job.events_dir, root_pid=pid)
    events, dropped, limit_hit, depth_dropped = build_events(raw, job.known or job.graph, job.max_events)
    warnings = list(dict.fromkeys([*job.warnings, *raw.warnings]))
    external = external_calls(raw, events)
    job.live.close()
    _remove(job.events_dir)
    status: RecordingStatus = "limit" if limit_hit and ended == "finished" else ended  # type: ignore[assignment]
    seconds = _seconds(duration_ms)
    kept = f"kept {len(events):,} events"
    if ended == "timeout":
        note = f"Stopped at the time limit of {job.timeout_s:g} s; {kept}."
    elif ended == "stopped":
        who = "because the server shut down" if job.stop_reason == "shutdown" else "by you"
        note = f"Stopped {who} after {seconds}; {kept}."
    elif exit_code:
        note = f"The program ended with exit code {exit_code} after {seconds}; {kept}."
    else:
        note = f"Finished in {seconds}; {kept}."
    if limit_hit:
        note += f" Recording stopped at the limit of {job.max_events:,} events; {dropped:,} more were not kept."
    elif depth_dropped:
        note += f" Calls deeper than {job.max_depth} were not kept ({depth_dropped:,})."
    return job.recording.model_copy(
        update={
            "status": status,
            "exit_code": exit_code,
            "duration_ms": duration_ms,
            "event_count": len(events),
            "dropped": dropped,
            "note": note,
            "stderr_tail": _stderr_tail(stderr, secrets_),
            "events": events,
            "warnings": warnings,
            "external_calls": external,
        }
    )


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.1f} s" if ms >= 100 else f"{ms} ms"


def _stderr_tail(stderr: bytes, secrets_: list[str]) -> str | None:
    text = stderr.decode(errors="replace")
    lines = text.rstrip().splitlines()[-STDERR_LINES:]
    tail = "\n".join(lines)[-STDERR_CHARS:]
    return mask(tail, secrets_) if tail.strip() else None


async def _read_tail(pipe: asyncio.StreamReader, into: bytearray) -> None:
    while chunk := await pipe.read(65536):
        into.extend(chunk)
        if len(into) > STDERR_KEEP:
            del into[: len(into) - STDERR_KEEP]


def _kill_group(pid: int) -> None:
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)


def _remove(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


class Busy(Exception):
    """A recording cannot start now (one is running for this import, or too many in the server)."""


class RecordingManager:
    """The running recordings of the server: at most one per import and MAX_RUNNING in all."""

    def __init__(self, store, max_running: int = MAX_RUNNING):
        self.store = store
        self.max_running = max_running
        self.jobs: dict[str, tuple[RecordJob, asyncio.Task]] = {}
        self.ended: dict[str, LiveView] = {}

    def running_ids(self) -> set[str]:
        return set(self.jobs)

    def live_view(self, recording_id: str) -> LiveView | None:
        """The live view of a running recording, or of one that has just ended while somebody looked."""
        entry = self.jobs.get(recording_id)
        return entry[0].live if entry is not None else self.ended.get(recording_id)

    def forget(self, recording_id: str) -> None:
        self.ended.pop(recording_id, None)

    def check_free(self, import_id: str) -> None:
        if any(job.recording.import_id == import_id for job, _ in self.jobs.values()):
            raise Busy("A recording of this import is already running.")
        if len(self.jobs) >= self.max_running:
            raise Busy(f"{self.max_running} recordings are already running. Wait for one to end or stop it.")

    def start(self, job: RecordJob) -> Recording:
        """Store the 'running' record and start the run in the background."""
        self.check_free(job.recording.import_id)
        if job.on_update is None:
            job.on_update = self.store.save
        self.store.save(job.recording)
        task = asyncio.get_running_loop().create_task(self._run(job))
        self.jobs[job.recording.id] = (job, task)
        return job.recording

    async def _run(self, job: RecordJob) -> None:
        try:
            recording = await run_recording(job)
        except asyncio.CancelledError:
            self.store.save(job.recording)  # what it had when it was cancelled
            raise
        except Exception as exc:  # a bug of ours: never leave the record 'running'
            recording = job.recording.model_copy(
                update={"status": "failed", "note": f"Recording failed unexpectedly ({type(exc).__name__})."}
            )
            _remove(job.events_dir)
        finally:
            if job.live.events:
                self.ended[job.recording.id] = job.live
                for old in list(self.ended)[:-KEPT_VIEWS]:
                    self.forget(old)
            self.jobs.pop(job.recording.id, None)
        self.store.save(recording)

    async def stop(self, recording_id: str, reason: str = "user") -> None:
        """Stop a running recording and wait until it is stored."""
        entry = self.jobs.get(recording_id)
        if entry is None:
            return
        job, task = entry
        job.stop_reason = reason
        job.stop.set()
        with suppress(asyncio.CancelledError):
            await asyncio.shield(task)

    async def wait(self, recording_id: str) -> None:
        entry = self.jobs.get(recording_id)
        if entry is not None:
            with suppress(asyncio.CancelledError):
                await asyncio.shield(entry[1])

    async def shutdown(self) -> None:
        """Stop every running recording; each keeps what it had."""
        await asyncio.gather(*(self.stop(rid, "shutdown") for rid in list(self.jobs)), return_exceptions=True)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
