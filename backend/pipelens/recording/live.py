"""The events of a run while it is still running (plan "ui-calm-3d", section 4.3).

`LiveView` reads the files the recorders are writing, a piece at a time and only when somebody asks.
It uses the parts of `raw.py` that also make the stored recording, but it cannot look ahead, so it
differs from the stored recording:

- every call is an event of its own: repeats are not joined (`repeats` is always 1), so the numbers
  `n` (and `call` and `parent`, which name an `n`) are not those of the stored recording;
- events of one thread are in order. Between processes the order is that of reading, because a
  recorder keeps what it has for up to about 0.1 s before it writes; compare `t_us` when it matters;
- it ends after MAX_LIVE_EVENTS events; the calls still open then get no end.

The live view is for looking; the stored recording is the record.
"""

from __future__ import annotations

import heapq
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pipelens.importer.facts import FactGraph, ProjectFacts
from pipelens.recording.format import LiveEvents, RecordedEvent, Recording
from pipelens.recording.raw import (
    CallNode,
    FactMatcher,
    RawEvent,
    RawFile,
    RawRun,
    close_newest,
    event_files,
    main_thread,
    recorded,
)

PAGE = 2_000  # events in one answer
MAX_LIVE_EVENTS = 100_000
PIECE = 1 << 18  # bytes read from one file at a time
MAX_REST = 1 << 25  # bytes kept of what nobody had asked for when the run ended
CURSOR = re.compile(r"(?:r(\d{1,12})\.(\d{1,18})|s(\d{1,12}))", re.ASCII)


class _GrowingFile(RawFile):
    """An event file that is read while a recorder still writes it."""

    def __init__(self, path: Path):
        super().__init__(path)
        self.position = 0
        self.rest: bytes | None = None  # set when the run has ended and the file is about to go

    def lines(self) -> list[bytes]:
        """The next whole lines. A half-written last line waits for its end."""
        data = self._read(PIECE)
        end = data.rfind(b"\n") + 1
        self.position += end
        return data[:end].split(b"\n")[:-1]

    def keep_rest(self, most: int) -> int:
        """Hold what is not read yet in memory; returns how many bytes that is."""
        self.rest = self._read(most)
        self.position = 0
        return len(self.rest)

    def _read(self, size: int) -> bytes:
        if self.rest is not None:
            return self.rest[self.position : self.position + size]
        try:
            with self.path.open("rb") as handle:
                handle.seek(self.position)
                return handle.read(size)
        except OSError:
            return b""


@dataclass
class _LiveCall(CallNode):
    n: int = 0
    function: str | None = None


class LiveView:
    """What the recorders of one run have written so far, as events numbered 1, 2, 3... in the order read.

    Requests read it in worker threads while the run goes on, hence the lock."""

    def __init__(self, events_dir: Path, graph: FactGraph | ProjectFacts | None):
        self.events_dir = events_dir
        self.graph = graph
        self.root_pid: int | None = None  # set when the program has started
        self.events: list[RecordedEvent] = []
        self._lock = threading.Lock()
        self._closed = False
        self._files: dict[Path, _GrowingFile] = {}
        self._run = RawRun(events={}, main=None, first_seen={})
        self._matcher: FactMatcher | None = None
        self._numbers: dict[tuple[int, int], int] = {}
        self._stacks: dict[tuple[int, int], list[_LiveCall]] = {}  # hooks without call ids (Python)
        self._by_id: dict[tuple[int, int], _LiveCall] = {}  # (pid, call id) (Node, Rust)

    def page(self, index: int) -> tuple[list[RecordedEvent], bool]:
        """At most PAGE events after the first `index` ones, and whether there are more right now."""
        with self._lock:
            while len(self.events) <= index + PAGE and self._read_more():
                pass
            return self.events[index : index + PAGE], len(self.events) > index + PAGE

    def close(self) -> None:
        """The run has ended and its files go away. Whoever was looking can still read on to the end."""
        with self._lock:
            self._closed = True
            if not self.events:  # nobody looked, or there was nothing yet: the stored recording has it all
                self._files.clear()
                return
            self._find_files()
            left = MAX_REST
            for source in self._files.values():
                left -= source.keep_rest(left)

    def _find_files(self) -> None:
        for path in event_files(self.events_dir):
            if path not in self._files:
                self._files[path] = _GrowingFile(path)

    def _read_more(self) -> bool:
        """Read a piece of every file; False when there is nothing new."""
        if len(self.events) >= MAX_LIVE_EVENTS:
            return False
        if not self._closed:
            self._find_files()
        found = False
        pieces: list[list[RawEvent]] = []
        for source in self._files.values():
            lines = source.lines()
            found = found or bool(lines)
            pieces.append([event for line in lines if (event := source.take(line, self._run)) is not None])
        for event in heapq.merge(*pieces, key=lambda event: event.t_us):  # keeps the order within a file
            self._add(event)
        return found

    def _add(self, event: RawEvent) -> None:
        n = len(self.events) + 1
        if event.kind == "c":
            made = self._open(event, n)
        else:
            made = self._end(event)
            if made is None:  # its call was not kept, so neither is its end (as in the stored recording)
                return
        by_id = event.cid is not None
        self.events.append(recorded(
            event, n, depth=made.depth, thread=self._number(event.thread), function=made.function,
            call=made.n if by_id and event.kind != "c" else None,
            parent=made.parent.n if by_id and event.kind == "c" and isinstance(made.parent, _LiveCall) else None,
        ))

    def _open(self, event: RawEvent, n: int) -> _LiveCall:
        if self._matcher is None:
            self._matcher = FactMatcher(self.graph)
        call = _LiveCall(event, n=n, function=self._matcher.function_of(event))
        if event.cid is not None:
            call.parent = self._by_id.get((event.thread[0], event.parent)) if event.parent is not None else None
            call.depth = call.parent.depth + 1 if call.parent is not None else 0
            self._by_id[(event.thread[0], event.cid)] = call
        else:
            stack = self._stacks.setdefault(event.thread, [])
            call.depth = len(stack)
            stack.append(call)
        return call

    def _end(self, event: RawEvent) -> _LiveCall | None:
        if event.cid is None:
            return close_newest(self._stacks.get(event.thread, []), event)
        call = self._by_id.get((event.thread[0], event.cid))
        if call is None or call.end is not None:
            return None
        call.end = event
        return call

    def _number(self, thread: tuple[int, int]) -> int:
        """0 for the main thread, the others in order of first use."""
        if self._run.main is None:
            self._run.main = main_thread(self._run, self.root_pid)
        if thread == self._run.main:
            return 0
        return self._numbers.setdefault(thread, len(self._numbers) + 1)


class BadCursor(ValueError):
    """Not a cursor this route gave out."""


def events_after(recording: Recording, view: LiveView | None, stored: Callable[[], list[RecordedEvent]],
                 after: str | None) -> LiveEvents:
    """The events after a cursor: from the live view while the program runs, else from the stored recording.

    A cursor is `r<events seen>.<time of the last one>` (live) or `s<events seen>` (stored). Who started
    with the live view stays on it after the end, so no event comes twice. If the server no longer has
    that view, the stored events that happened later than the last one seen are given.
    `recording` must have been read before this call: then an ended status means that all events are there."""
    match = CURSOR.fullmatch(after or "r0.0")
    if match is None:
        raise BadCursor("Not a cursor of this route.")
    seen, seen_t = int(match[1] or 0), int(match[2] or 0)
    from_stored = match[3] is not None
    running = recording.status in ("building", "running")
    if not from_stored and view is not None and (running or seen):
        events, more = view.page(seen)
        last_t = max([seen_t, *(event.t_us for event in events)])
        return LiveEvents(status=recording.status, cursor=f"r{seen + len(events)}.{last_t}", events=events, more=more)
    if running:  # between two states: nothing to read at this moment
        return LiveEvents(status=recording.status, cursor=after or "r0.0", events=[], more=False)
    everything = stored()
    start = int(match[3]) if from_stored else 0
    if seen:
        start = next((i for i, event in enumerate(everything) if event.t_us > seen_t), len(everything))
    events = everything[start : start + PAGE]
    return LiveEvents(status=recording.status, cursor=f"s{start + len(events)}", events=events,
                      more=len(everything) > start + PAGE)
