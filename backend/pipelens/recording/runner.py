"""Record a run, parent side (plan "walkthrough, stage 2", section 3).

The user's command is split into words (no shell) and started in its own process group, in the
project root, with a small base environment plus the variables the user named, and with the hook
folder on PYTHONPATH. On the end, a time limit, Stop or server shutdown the whole group is killed
and waited for. The events the child wrote are then read, cut to the limits, folded (repeats),
matched to fact ids and stored.
"""

from __future__ import annotations

import asyncio
import heapq
import json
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

from pipelens.importer.facts import FactGraph, FunctionFact
from pipelens.importer.fetch import SKIP_DIRS
from pipelens.recording.format import (
    MAX_DEPTH,
    MAX_EVENTS,
    ExternalCallSeen,
    RecordedEvent,
    Recording,
    RecordingStatus,
)
from pipelens.recording.mask import mask
from pipelens.runner.executors.code import child_environment  # noqa: F401  (also used by the API)

HOOK_DIR = Path(__file__).resolve().parent / "python_hook"
CHILD_MAX_EVENTS = 200_000  # raw lines one process may write; folding repeats happens later
STDERR_KEEP = 64_000
STDERR_LINES = 20
STDERR_CHARS = 4_000
CLEANUP_S = 2
MAX_RUNNING = 2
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
    events, dropped, limit_hit, depth_dropped = build_events(raw, job.graph, job.max_events)
    warnings = list(dict.fromkeys([*job.warnings, *raw.warnings]))
    external = _external_calls(raw, events)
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


# --------------------------------------------------------------------------- reading what the child wrote


@dataclass
class RawEvent:
    kind: str  # "c", "r", "e"
    name: str
    file: str
    line: int
    t_us: int
    thread: tuple[int, int]  # (pid, thread ident)
    caller_line: int | None = None
    error: str | None = None
    preview: str | None = None
    cid: int | None = None  # stage 4 hooks: the call's id (on its call, return and error)
    parent: int | None = None  # stage 4 hooks: the id of the call it was made from
    fid: str | None = None  # stage 4 hooks: the fact id from the offset table
    seq: int = 0  # order in which it was written within its process


@dataclass
class RawRun:
    events: dict[tuple[int, int], list[RawEvent]]  # per thread, in the order written
    main: tuple[int, int] | None
    first_seen: dict[tuple[int, int], int]
    depth_dropped: int = 0
    limit_dropped: int = 0
    warnings: list[str] = field(default_factory=list)
    http: list[tuple[int, str, tuple[int, int], int | None]] = field(default_factory=list)  # (t, text, thread, parent id)
    n_by_cid: dict[int, int] = field(default_factory=dict)  # filled by build_events: hook call id -> n


def read_raw(events_dir: Path, root_pid: int | None) -> RawRun:
    """All JSON lines of all processes. A cut last line (killed mid-write) is skipped."""
    run = RawRun(events={}, main=None, first_seen={})
    procs: list[tuple[int, int, int]] = []  # (start t, pid, main ident)
    if not events_dir.is_dir():
        return run
    seq = 0
    for path in sorted(events_dir.glob("*.jsonl")):
        pid, depth_drop, limit_drop = 0, 0, 0
        if path.stem.isdigit():
            pid = int(path.stem)
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    item: dict[str, Any] = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(item, dict):
                    continue
                seq += 1
                if "w" in item:
                    if isinstance(item["w"], str) and item["w"] not in run.warnings:
                        run.warnings.append(item["w"][:300])
                elif "http" in item:
                    run.http.append((int(item.get("t", 0)), str(item["http"])[:200], (pid, int(item.get("h", 0))),
                                     item.get("p")))
                elif "proc" in item:
                    pid = int(item["proc"])
                    procs.append((int(item.get("t", 0)), pid, int(item.get("main", 0))))
                elif "dd" in item:
                    depth_drop, limit_drop = int(item["dd"]), int(item["ld"])
                elif "k" in item and item["k"] in ("c", "r", "e"):
                    thread = (pid, int(item.get("h", 0)))
                    event = RawEvent(
                        kind=item["k"],
                        name=str(item.get("q", "?")),
                        file=str(item.get("f", "")),
                        line=int(item.get("l", 0)),
                        t_us=int(item.get("t", 0)),
                        thread=thread,
                        caller_line=item.get("cl"),
                        error=item.get("x"),
                        preview=item.get("v"),
                        cid=item.get("i"),
                        parent=item.get("p"),
                        fid=item.get("fid"),
                        seq=seq,
                    )
                    run.events.setdefault(thread, []).append(event)
                    run.first_seen.setdefault(thread, event.t_us)
        run.depth_dropped += depth_drop
        run.limit_dropped += limit_drop
    if procs:
        procs.sort()
        chosen = next((p for p in procs if p[1] == root_pid), procs[0])
        run.main = (chosen[1], chosen[2])
    return run


# --------------------------------------------------------------------------- folding repeats


@dataclass
class _Node:
    call: RawEvent
    end: RawEvent | None = None
    children: list["_Node"] = field(default_factory=list)
    repeats: int = 1
    signature: tuple | None = None
    parent: "_Node | None" = None
    depth: int = 0


def _tree(events: list[RawEvent]) -> list[_Node]:
    roots: list[_Node] = []
    stack: list[_Node] = []
    for event in events:
        if event.kind == "c":
            node = _Node(event)
            (stack[-1].children if stack else roots).append(node)
            stack.append(node)
            continue
        # a return or error closes the newest open call of that function
        for i in range(len(stack) - 1, -1, -1):
            if stack[i].call.name == event.name and stack[i].call.file == event.file:
                stack[i].end = event
                del stack[i:]
                break
    return roots


def _fold(nodes: list[_Node]) -> list[_Node]:
    """Merge a call into the one just before it when it is the same call with the same subtree."""
    kept: list[_Node] = []
    for node in nodes:
        node.children = _fold(node.children)
        end = node.end
        node.signature = (
            node.call.name, node.call.file, node.call.line, node.call.caller_line,
            None if end is None else (end.kind, end.error),
            tuple((child.signature, child.repeats) for child in node.children),
        )
        previous = kept[-1] if kept else None
        # calls with ids (stage 4) can overlap (async): only one that started after the previous ended folds
        overlapping = (node.call.cid is not None and previous is not None
                       and (previous.end is None or previous.end.seq > node.call.seq))
        if previous is not None and end is not None and previous.signature == node.signature and not overlapping:
            previous.repeats += node.repeats
            continue
        kept.append(node)
    return kept


def _flatten(nodes: list[_Node], depth: int = 0):
    """(event, depth, repeats, node) in order; a call is followed by its subtree and its end."""
    for node in nodes:
        yield node.call, depth, node.repeats, node
        yield from _flatten(node.children, depth + 1)
        if node.end is not None:
            yield node.end, depth, node.repeats, node


# --------------------------------------------------------------------------- matching to facts


class FactMatcher:
    """Finds the fact id of a recorded function by its file and first line (or name)."""

    def __init__(self, graph: FactGraph | None):
        self.by_line: dict[tuple[str, int], str] = {}
        self.by_file: dict[str, list[FunctionFact]] = {}
        for function in graph.functions if graph else []:
            self.by_line.setdefault((function.file, function.line), function.id)
            self.by_file.setdefault(function.file, []).append(function)
        self.cache: dict[tuple[str, int, str], str | None] = {}

    def find(self, file: str, line: int, name: str) -> str | None:
        key = (file, line, name)
        if key not in self.cache:
            self.cache[key] = self._find(file, line, name)
        return self.cache[key]

    def _find(self, file: str, line: int, name: str) -> str | None:
        if name == "<module>":
            return next((f.id for f in self.by_file.get(file, []) if f.kind == "module"), None)
        if (file, line) in self.by_line:
            return self.by_line[(file, line)]
        plain = name.replace(".<locals>", "")
        same = [f for f in self.by_file.get(file, []) if f.qualname in (name, plain) or f.name == plain.rsplit(".", 1)[-1]]
        # a decorated function starts at its first decorator; the fact's line is the "def" line
        below = [f for f in same if 0 <= f.line - line <= 20]
        if below:
            return min(below, key=lambda f: f.line).id
        exact = [f for f in same if f.qualname in (name, plain)]
        return exact[0].id if len(exact) == 1 else None


def _thread_numbers(run: RawRun) -> dict[tuple[int, int], int]:
    threads = sorted(run.events, key=lambda t: (t != run.main, run.first_seen[t]))
    numbers = {thread: number for number, thread in enumerate(threads)}
    if run.main not in numbers and threads:  # the main thread recorded nothing: no thread 0
        numbers = {thread: number + 1 for number, thread in enumerate(threads)}
    return numbers


def build_events(run: RawRun, graph: FactGraph | None, max_events: int = MAX_EVENTS
                 ) -> tuple[list[RecordedEvent], int, bool, int]:
    """Kept events (all threads, in time order), dropped count, whether the event limit was hit, depth drops."""
    if any(event.cid is not None for events in run.events.values() for event in events):
        return _build_by_id(run, graph, max_events)
    threads = sorted(run.events, key=lambda t: (t != run.main, run.first_seen[t]))
    numbers = _thread_numbers(run)
    streams = []
    for thread in threads:
        flat = [(event.t_us, numbers[thread], seq, event, depth, repeats, node)
                for seq, (event, depth, repeats, node) in enumerate(_flatten(_fold(_tree(run.events[thread]))))]
        streams.append(flat)
    matcher = FactMatcher(graph)
    events: list[RecordedEvent] = []
    open_calls: dict[int, int] = {}  # thread -> kept calls without their end yet
    skipping: dict[int, Any] = {}  # thread -> the dropped node whose subtree is being skipped
    dropped = run.limit_dropped + run.depth_dropped
    limit_hit = run.limit_dropped > 0
    function_of: dict[int, str | None] = {}
    for t_us, thread, _, event, depth, repeats, node in heapq.merge(*streams, key=lambda item: item[:3]):
        if thread in skipping:
            dropped += 1
            if event is skipping[thread].end:
                del skipping[thread]
            continue
        if event.kind == "c":
            if len(events) + sum(open_calls.values()) + 1 > max_events:
                limit_hit = True
                dropped += 1
                skipping[thread] = node  # its subtree and end are dropped too (to the stream's end if unclosed)
                continue
            open_calls[thread] = open_calls.get(thread, 0) + 1
            function_of[id(node)] = matcher.find(event.file, event.line, event.name)
        else:
            open_calls[thread] -= 1
        events.append(
            RecordedEvent(
                n=len(events) + 1,
                kind={"c": "call", "r": "return", "e": "error"}[event.kind],
                name=event.name,
                file=event.file,
                line=event.line,
                t_us=max(0, t_us),
                depth=depth,
                thread=thread,
                function=function_of.get(id(node)),
                error=event.error if event.kind == "e" else None,
                preview=event.preview,
                repeats=repeats,
            )
        )
    return events, dropped, limit_hit, run.depth_dropped


def _build_by_id(run: RawRun, graph: FactGraph | None, max_events: int
                  ) -> tuple[list[RecordedEvent], int, bool, int]:
    """Stage 4 hooks give each call an id and its parent's id. One tree per process (async work may move
    between threads), folded like the Python ones, then played back in the order it was written."""
    numbers = _thread_numbers(run)
    graph_ids = {f.id for f in graph.functions} if graph else set()
    matcher = FactMatcher(graph)
    by_process: dict[int, list[RawEvent]] = {}
    for (pid, _), events in run.events.items():
        by_process.setdefault(pid, []).extend(events)
    streams = []
    for pid, events in by_process.items():
        events.sort(key=lambda e: e.seq)
        nodes: dict[int, _Node] = {}
        roots: list[_Node] = []
        for event in events:
            if event.kind == "c":
                node = _Node(event)
                parent = nodes.get(event.parent) if event.parent is not None else None
                node.parent = parent
                (parent.children if parent is not None else roots).append(node)
                if event.cid is not None:
                    nodes[event.cid] = node
            else:
                node = nodes.get(event.cid) if event.cid is not None else None
                if node is not None and node.end is None:
                    node.end = event
        kept: list[tuple[RawEvent, int, int, _Node]] = []

        def collect(level: list[_Node], depth: int) -> None:
            for node in level:
                node.depth = depth
                kept.append((node.call, depth, node.repeats, node))
                if node.end is not None:
                    kept.append((node.end, depth, node.repeats, node))
                collect(node.children, depth + 1)

        collect(_fold(roots), 0)
        kept.sort(key=lambda item: item[0].seq)
        streams.append(kept)
    events_out: list[RecordedEvent] = []
    n_of: dict[int, int] = {}
    skipped: set[int] = set()
    open_calls = 0
    dropped = run.limit_dropped + run.depth_dropped
    limit_hit = run.limit_dropped > 0
    function_of: dict[int, str | None] = {}
    for event, depth, repeats, node in heapq.merge(*streams, key=lambda item: item[0].t_us):
        key = id(node)
        if event.kind == "c":
            if node.parent is not None and id(node.parent) in skipped:
                skipped.add(key)
                dropped += 1
                continue
            if len(events_out) + open_calls + 1 > max_events:
                limit_hit = True
                skipped.add(key)
                dropped += 1
                continue
            open_calls += 1
            n_of[key] = len(events_out) + 1
            if event.fid is not None:
                function_of[key] = event.fid if event.fid in graph_ids else None
            else:
                function_of[key] = matcher.find(event.file, event.line, event.name)
        else:
            if key in skipped or key not in n_of:
                dropped += 1
                continue
            open_calls -= 1
        events_out.append(
            RecordedEvent(
                n=len(events_out) + 1,
                kind={"c": "call", "r": "return", "e": "error"}[event.kind],
                name=event.name,
                file=event.file,
                line=event.line,
                t_us=max(0, event.t_us),
                depth=depth,
                thread=numbers.get(event.thread, 0),
                function=function_of.get(key),
                error=event.error if event.kind == "e" else None,
                preview=event.preview,
                repeats=repeats,
                call=n_of[key] if event.kind != "c" else None,
                parent=n_of.get(id(node.parent)) if event.kind == "c" and node.parent is not None else None,
            )
        )
    # the parent ids the hooks wrote are theirs; keep the map from hook id to n for external calls
    run.n_by_cid = {node.call.cid: n for stream in streams for _, _, _, node in stream
                    if node.call.cid is not None and (n := n_of.get(id(node))) is not None}
    return events_out, dropped, limit_hit, run.depth_dropped


def _external_calls(run: RawRun, events: list[RecordedEvent]) -> list[ExternalCallSeen]:
    """HTTP requests the Node hook saw (only written with previews on), under the call that made them."""
    n_by_cid = run.n_by_cid
    numbers = _thread_numbers(run)
    return [
        ExternalCallSeen(t_us=max(0, t), text=mask(text), caller=n_by_cid.get(parent) if parent is not None else None,
                         thread=numbers.get(thread, 0))
        for t, text, thread, parent in sorted(run.http)[:1000]
    ]


class Busy(Exception):
    """A recording cannot start now (one is running for this import, or too many in the server)."""


class RecordingManager:
    """The running recordings of the server: at most one per import and MAX_RUNNING in all."""

    def __init__(self, store, max_running: int = MAX_RUNNING):
        self.store = store
        self.max_running = max_running
        self.jobs: dict[str, tuple[RecordJob, asyncio.Task]] = {}

    def running_ids(self) -> set[str]:
        return set(self.jobs)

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
