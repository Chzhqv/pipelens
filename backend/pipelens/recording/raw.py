"""From the lines the recorders write to recorded events (Python, Node and Rust alike).

A recorder writes one JSON-lines file per process. `read_raw` reads them all after the run and
`build_events` makes the stored events of them: cut to the limits, folded (repeats) and matched to
fact ids. `live.py` reads the same files piece by piece while the program runs, with the same parts.
"""

from __future__ import annotations

import heapq
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipelens.importer.facts import FactGraph, FunctionFact, ProjectFacts
from pipelens.recording.format import MAX_EVENTS, ExternalCallSeen, RecordedEvent
from pipelens.recording.mask import mask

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
    processes: list[tuple[int, int, int]] = field(default_factory=list)  # (start t, pid, main thread ident)
    lines: int = 0  # read so far, over all files


class RawFile:
    """The event file of one process. What is not a call goes straight into the run."""

    def __init__(self, path: Path):
        self.path = path
        self.pid = int(path.stem) if path.stem.isdigit() else 0
        self.depth_drop = 0
        self.limit_drop = 0

    def take(self, line: bytes, run: RawRun) -> RawEvent | None:
        """The call, return or error of one line; None for every other line, and for a cut one."""
        try:
            item: dict[str, Any] = json.loads(line.decode("utf-8", errors="replace"))
        except ValueError:
            return None
        if not isinstance(item, dict):
            return None
        run.lines += 1
        if "w" in item:
            if isinstance(item["w"], str) and item["w"] not in run.warnings:
                run.warnings.append(item["w"][:300])
        elif "http" in item:
            run.http.append((int(item.get("t", 0)), str(item["http"])[:200], (self.pid, int(item.get("h", 0))),
                             item.get("p")))
        elif "proc" in item:
            self.pid = int(item["proc"])
            run.processes.append((int(item.get("t", 0)), self.pid, int(item.get("main", 0))))
        elif "dd" in item:
            self.depth_drop, self.limit_drop = int(item["dd"]), int(item["ld"])
        elif "k" in item and item["k"] in ("c", "r", "e"):
            return RawEvent(
                kind=item["k"],
                name=str(item.get("q", "?")),
                file=str(item.get("f", "")),
                line=int(item.get("l", 0)),
                t_us=int(item.get("t", 0)),
                thread=(self.pid, int(item.get("h", 0))),
                caller_line=item.get("cl"),
                error=item.get("x"),
                preview=item.get("v"),
                cid=item.get("i"),
                parent=item.get("p"),
                fid=item.get("fid"),
                seq=run.lines,
            )
        return None


def event_files(events_dir: Path) -> list[Path]:
    """One file per process, in a fixed order; empty while there is none."""
    return sorted(events_dir.glob("*.jsonl")) if events_dir.is_dir() else []


def main_thread(run: RawRun, root_pid: int | None) -> tuple[int, int] | None:
    """The main thread of the started process, else of the first one that was recorded."""
    if not run.processes:
        return None
    processes = sorted(run.processes)
    chosen = next((p for p in processes if p[1] == root_pid), processes[0])
    return chosen[1], chosen[2]


def read_raw(events_dir: Path, root_pid: int | None) -> RawRun:
    """All JSON lines of all processes. A cut last line (killed mid-write) is skipped."""
    run = RawRun(events={}, main=None, first_seen={})
    for path in event_files(events_dir):
        source = RawFile(path)
        with path.open("rb") as handle:
            for line in handle:
                event = source.take(line, run)
                if event is not None:
                    run.events.setdefault(event.thread, []).append(event)
                    run.first_seen.setdefault(event.thread, event.t_us)
        run.depth_dropped += source.depth_drop
        run.limit_dropped += source.limit_drop
    run.main = main_thread(run, root_pid)
    return run


# --------------------------------------------------------------------------- folding repeats


@dataclass
class CallNode:
    call: RawEvent
    end: RawEvent | None = None
    children: list["CallNode"] = field(default_factory=list)
    repeats: int = 1
    signature: tuple | None = None
    parent: "CallNode | None" = None
    depth: int = 0


def close_newest(stack: list[CallNode], event: RawEvent) -> CallNode | None:
    """A return or error without a call id closes the newest open call of that function (and all it left open)."""
    for i in range(len(stack) - 1, -1, -1):
        if stack[i].call.name == event.name and stack[i].call.file == event.file:
            node = stack[i]
            del stack[i:]
            return node
    return None


def _tree(events: list[RawEvent]) -> list[CallNode]:
    roots: list[CallNode] = []
    stack: list[CallNode] = []
    for event in events:
        if event.kind == "c":
            node = CallNode(event)
            (stack[-1].children if stack else roots).append(node)
            stack.append(node)
            continue
        node = close_newest(stack, event)
        if node is not None:
            node.end = event
    return roots


def _fold(nodes: list[CallNode]) -> list[CallNode]:
    """Merge a call into the one just before it when it is the same call with the same subtree."""
    kept: list[CallNode] = []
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


def _flatten(nodes: list[CallNode], depth: int = 0) -> Iterator[tuple[RawEvent, int, int, CallNode]]:
    """(event, depth, repeats, node) in order; a call is followed by its subtree and its end."""
    for node in nodes:
        yield node.call, depth, node.repeats, node
        yield from _flatten(node.children, depth + 1)
        if node.end is not None:
            yield node.end, depth, node.repeats, node


# --------------------------------------------------------------------------- matching to facts


class FactMatcher:
    """Finds the fact id of a recorded function by its file and first line (or name)."""

    def __init__(self, graph: FactGraph | ProjectFacts | None):
        self.by_line: dict[tuple[str, int], str] = {}
        self.by_file: dict[str, list[FunctionFact]] = {}
        self.ids = {function.id for function in graph.functions} if graph else set()
        for function in graph.functions if graph else []:
            self.by_line.setdefault((function.file, function.line), function.id)
            self.by_file.setdefault(function.file, []).append(function)
        self.cache: dict[tuple[str, int, str], str | None] = {}

    def function_of(self, call: RawEvent) -> str | None:
        """The id the hook wrote, when the graph has it; without one, by file and line."""
        if call.fid is not None:
            return call.fid if call.fid in self.ids else None
        return self.find(call.file, call.line, call.name)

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


def recorded(event: RawEvent, n: int, *, depth: int, thread: int, function: str | None, repeats: int = 1,
             call: int | None = None, parent: int | None = None) -> RecordedEvent:
    return RecordedEvent(
        n=n,
        kind={"c": "call", "r": "return", "e": "error"}[event.kind],
        name=event.name,
        file=event.file,
        line=event.line,
        t_us=max(0, event.t_us),
        depth=depth,
        thread=thread,
        function=function,
        error=event.error if event.kind == "e" else None,
        preview=event.preview,
        repeats=repeats,
        call=call,
        parent=parent,
    )


def build_events(run: RawRun, graph: FactGraph | ProjectFacts | None, max_events: int = MAX_EVENTS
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
            function_of[id(node)] = matcher.function_of(event)
        else:
            open_calls[thread] -= 1
        events.append(recorded(event, len(events) + 1, depth=depth, thread=thread, function=function_of.get(id(node)),
                               repeats=repeats))
    return events, dropped, limit_hit, run.depth_dropped


def _build_by_id(run: RawRun, graph: FactGraph | ProjectFacts | None, max_events: int
                  ) -> tuple[list[RecordedEvent], int, bool, int]:
    """Stage 4 hooks give each call an id and its parent's id. One tree per process (async work may move
    between threads), folded like the Python ones, then played back in the order it was written."""
    numbers = _thread_numbers(run)
    matcher = FactMatcher(graph)
    by_process: dict[int, list[RawEvent]] = {}
    for (pid, _), events in run.events.items():
        by_process.setdefault(pid, []).extend(events)
    streams = []
    for pid, events in by_process.items():
        events.sort(key=lambda e: e.seq)
        nodes: dict[int, CallNode] = {}
        roots: list[CallNode] = []
        for event in events:
            if event.kind == "c":
                node = CallNode(event)
                parent = nodes.get(event.parent) if event.parent is not None else None
                node.parent = parent
                (parent.children if parent is not None else roots).append(node)
                if event.cid is not None:
                    nodes[event.cid] = node
            else:
                node = nodes.get(event.cid) if event.cid is not None else None
                if node is not None and node.end is None:
                    node.end = event
        kept: list[tuple[RawEvent, int, int, CallNode]] = []

        def collect(level: list[CallNode], depth: int) -> None:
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
            function_of[key] = matcher.function_of(event)
        else:
            if key in skipped or key not in n_of:
                dropped += 1
                continue
            open_calls -= 1
        events_out.append(recorded(
            event, len(events_out) + 1, depth=depth, thread=numbers.get(event.thread, 0), function=function_of.get(key),
            repeats=repeats, call=n_of[key] if event.kind != "c" else None,
            parent=n_of.get(id(node.parent)) if event.kind == "c" and node.parent is not None else None,
        ))
    # the parent ids the hooks wrote are theirs; keep the map from hook id to n for external calls
    run.n_by_cid = {node.call.cid: n for stream in streams for _, _, _, node in stream
                    if node.call.cid is not None and (n := n_of.get(id(node))) is not None}
    return events_out, dropped, limit_hit, run.depth_dropped


def external_calls(run: RawRun, events: list[RecordedEvent]) -> list[ExternalCallSeen]:
    """HTTP requests the Node hook saw (only written with previews on), under the call that made them."""
    n_by_cid = run.n_by_cid
    numbers = _thread_numbers(run)
    return [
        ExternalCallSeen(t_us=max(0, t), text=mask(text), caller=n_by_cid.get(parent) if parent is not None else None,
                         thread=numbers.get(thread, 0))
        for t, text, thread, parent in sorted(run.http)[:1000]
    ]
