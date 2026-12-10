"""Replay: a recording becomes a tour for the stage 1 player (plan "walkthrough, stage 2", section 5).

Only what the recording says is shown: one 'enter' stop per recorded call of a function that has a
box on the map, one 'return' stop when it ended. A recorded function without a box gets no stop;
the calls it made hang under the nearest caller that has one. Only the main thread is played
(stage 2, Python). Node and Rust recordings (events with `call`/`parent`) play every thread in recorded
order; a stop that ran off the main thread says so in its text.
"""

from __future__ import annotations

from dataclasses import dataclass

from pipelens.flow.schema import Flow, StepNode
from pipelens.importer.facts import CallEdge, FactGraph, FunctionFact
from pipelens.recording.format import RecordedEvent, RecordedStop, RecordedTour, Recording

MAX_STOPS = 400


class MapIndex:
    """The FactGraph and the map, looked up by id (shared with the overlay)."""

    def __init__(self, graph: FactGraph, flow: Flow):
        self.functions: dict[str, FunctionFact] = {f.id: f for f in graph.functions}
        self.edges: dict[tuple[str, str], list[CallEdge]] = {}
        for edge in graph.edges:
            self.edges.setdefault((edge.caller, edge.callee), []).append(edge)
        self.box: dict[str, str] = {}
        for node in flow.nodes:
            if isinstance(node, StepNode):
                for fact_id in node.settings.fact_ids:
                    self.box.setdefault(fact_id, node.id)
        self.edge_ids: dict[tuple[str, str], str] = {}
        self.calls_edges: list[str] = []
        for edge in flow.edges:
            if edge.kind == "calls":
                self.edge_ids.setdefault((edge.source, edge.target), edge.id)
                self.calls_edges.append(edge.id)

    def box_of(self, function_id: str | None) -> str | None:
        if function_id is None or function_id not in self.functions:
            return None
        return self.box.get(function_id)

    def map_edge(self, from_box: str, to_box: str) -> str | None:
        return None if from_box == to_box else self.edge_ids.get((from_box, to_box))

    def name(self, function_id: str | None, fallback: str) -> str:
        function = self.functions.get(function_id or "")
        if function is None:
            return fallback
        return f"{function.module} (top-level code)" if function.kind == "module" else function.qualname


def durations(events: list[RecordedEvent]) -> dict[int, tuple[int | None, RecordedEvent | None]]:
    """Call event n -> (how long it took in microseconds, its return/error event)."""
    result: dict[int, tuple[int | None, RecordedEvent | None]] = {}
    stacks: dict[int, list[RecordedEvent]] = {}
    for event in events:
        stack = stacks.setdefault(event.thread, [])
        if event.kind == "call":
            stack.append(event)
            result[event.n] = (None, None)
            continue
        for i in range(len(stack) - 1, -1, -1):
            if stack[i].name == event.name and stack[i].file == event.file:
                result[stack[i].n] = (max(0, event.t_us - stack[i].t_us), event)
                del stack[i:]
                break
    return result


def took(duration_us: int | None) -> str:
    if duration_us is None:
        return ""
    if duration_us < 1000:
        return f"{duration_us} µs"
    if duration_us < 10_000:
        return f"{duration_us / 1000:.1f}".rstrip("0").rstrip(".") + " ms"
    if duration_us < 1_000_000:
        return f"{duration_us // 1000} ms"
    return f"{duration_us / 1_000_000:.1f} s"


@dataclass
class _Frame:
    event: RecordedEvent
    function: str | None
    box: str | None
    enter: RecordedStop | None = None  # its enter stop, when it has a box


class _Cut(Exception):
    pass


class _Replay:
    def __init__(self, index: MapIndex, timing: dict[int, tuple[int | None, RecordedEvent | None]]):
        self.index = index
        self.timing = timing
        self.stops: list[RecordedStop] = []
        self.stack: list[_Frame] = []

    def boxed(self) -> list[_Frame]:
        return [frame for frame in self.stack if frame.box is not None]

    def code(self, frame: _Frame) -> str:
        return f"`{self.index.name(frame.function, frame.event.name)}`"

    def add(self, **fields) -> RecordedStop:
        stop = RecordedStop(n=len(self.stops) + 1, confidence="exact", option=None, seen_at=None, **fields)
        self.stops.append(stop)
        return stop

    def call(self, event: RecordedEvent) -> None:
        box = self.index.box_of(event.function)
        frame = _Frame(event, event.function if box else None, box)
        if box is None:
            self.stack.append(frame)
            return
        open_boxed = self.boxed()
        if len(self.stops) + 1 + len(open_boxed) + 1 > MAX_STOPS:
            raise _Cut()
        caller = open_boxed[-1] if open_boxed else None
        self.stack.append(frame)
        duration, _ = self.timing.get(event.n, (None, None))
        callee = self.index.functions[event.function]
        time_text = f"Took {took(duration)}." if duration is not None else "It had not returned when the recording ended."
        if event.repeats > 1 and duration is not None:
            time_text = f"The first call took {took(duration)}."
        if caller is None:
            if not self.stops:
                text = f"Start: {self.code(frame)}. {time_text}"
            else:
                text = f"{self.code(frame)} was called. {time_text}"
            edge_id, file, line, from_box = None, callee.file, callee.line, None
        else:
            edges = self.index.edges.get((caller.function, callee.id), [])
            if edges:
                file, line = self.index.functions[caller.function].file, min(e.line for e in edges)
            else:
                file, line = callee.file, callee.line
            from_box = caller.box
            edge_id = self.index.map_edge(caller.box, box)
            times = f" {event.repeats} times in a row" if event.repeats > 1 else ""
            text = f"{self.code(caller)} called {self.code(frame)}{times}. {time_text}"
        frame.enter = self.add(
            kind="enter",
            function=callee.id,
            node_id=box,
            from_node_id=from_box,
            edge_id=edge_id,
            backwards=False,
            file=file,
            line=line,
            depth=len(open_boxed),
            text=text,
            duration_us=duration,
            repeats=event.repeats,
            preview=event.preview,
        )

    def end(self, event: RecordedEvent) -> None:
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i].event.name == event.name and self.stack[i].event.file == event.file:
                frames = self.stack[i:]
                del self.stack[i:]
                break
        else:
            return
        # frames under it that never ended (should not happen) close silently with it
        frame = frames[0]
        if frame.box is not None:
            self._return(frame, event)

    def _return(self, frame: _Frame, event: RecordedEvent | None) -> None:
        open_boxed = self.boxed()
        caller = open_boxed[-1] if open_boxed else None
        if caller is None or frame.enter is None:
            return
        back = f"Back in {self.code(caller)}."
        if event is not None and event.kind == "error":
            raised = f"`{event.error}`" if event.error else "an exception"
            text = f"{self.code(frame)} raised {raised}. {back}"
        else:
            text = back
        enter = frame.enter
        self.add(
            kind="return",
            function=caller.function,
            node_id=caller.box,
            from_node_id=frame.box,
            edge_id=enter.edge_id,
            backwards=enter.edge_id is not None,
            file=enter.file,
            line=enter.line,
            depth=len(open_boxed) - 1,
            text=text,
            duration_us=enter.duration_us,
            repeats=enter.repeats,
            preview=event.preview if event is not None else None,
        )

    def close_all(self) -> None:
        """On a cut: every open call gets its return, as in stage 1."""
        while self.stack:
            frame = self.stack.pop()
            if frame.box is not None:
                self._return(frame, None)


class _ReplayById(_Replay):
    """Stage 4 recordings (Node, Rust): every thread in recorded order; the caller is the parent call and a
    return closes the call it names, so overlapping async calls do not get mixed up."""

    def __init__(self, index: MapIndex, timing):
        super().__init__(index, timing)
        self.frames: dict[int, _Frame] = {}
        self.open: dict[int, _Frame] = {}
        self.thread = 0

    def chain(self, parent: int | None) -> list[_Frame]:
        frames = []
        while parent is not None and parent in self.frames:
            frames.append(self.frames[parent])
            parent = self.frames[parent].event.parent
        return frames[::-1]

    def add(self, **fields) -> RecordedStop:
        if self.thread:
            fields["text"] = f"{fields['text']} (on thread {self.thread})"
        return super().add(**fields)

    def call(self, event: RecordedEvent) -> None:
        self.stack = self.chain(event.parent)
        self.thread = event.thread
        super().call(event)
        frame = self.stack[-1]
        self.frames[event.n] = self.open[event.n] = frame

    def end(self, event: RecordedEvent) -> None:
        frame = self.open.pop(event.call, None) if event.call is not None else None
        if frame is None:
            return
        self.stack = self.chain(frame.event.parent)
        self.thread = event.thread
        if frame.box is not None:
            self._return(frame, event)

    def close_all(self) -> None:
        for n in sorted(self.open, reverse=True):
            frame = self.open.pop(n)
            self.stack = self.chain(frame.event.parent)
            self.thread = frame.event.thread
            if frame.box is not None:
                self._return(frame, None)

    def still_open(self) -> int:
        return sum(1 for frame in self.open.values() if frame.box is not None)


def durations_by_call(events: list[RecordedEvent]) -> dict[int, tuple[int | None, RecordedEvent | None]]:
    calls = {event.n: event for event in events if event.kind == "call"}
    result: dict[int, tuple[int | None, RecordedEvent | None]] = {n: (None, None) for n in calls}
    for event in events:
        if event.kind != "call" and event.call in calls:
            result[event.call] = (max(0, event.t_us - calls[event.call].t_us), event)
    return result


def build_recorded_tour(recording: Recording, graph: FactGraph, flow: Flow) -> RecordedTour:
    index = MapIndex(graph, flow)
    if any(event.call is not None or event.parent is not None for event in recording.events):
        return _tour_by_id(recording, index)
    main = [event for event in recording.events if event.thread == 0]
    replay = _Replay(index, durations(main))
    cut: list[str] = []
    try:
        for event in main:
            if event.kind == "call":
                replay.call(event)
            else:
                replay.end(event)
    except _Cut:
        replay.close_all()
        cut.append(f"The recorded tour stops after {MAX_STOPS} stops, so it does not show every call.")
    still_open = len(replay.boxed())
    if still_open:
        calls = "call was" if still_open == 1 else "calls were"
        cut.append(f"The run ended while {still_open} {calls} still running.")
    others = len({event.thread for event in recording.events if event.thread != 0})
    if others:
        cut.append(f"{others} other thread{' is' if others == 1 else 's are'} not shown.")
    if not replay.stops:
        cut.insert(0, "Nothing on the map was called on the main thread.")
    return RecordedTour(
        import_id=recording.import_id,
        recording_id=recording.id,
        start=replay.stops[0].function if replay.stops else "",
        source="trace",
        stops=replay.stops,
        cut=" ".join(cut) or None,
    )


def _tour_by_id(recording: Recording, index: MapIndex) -> RecordedTour:
    replay = _ReplayById(index, durations_by_call(recording.events))
    cut: list[str] = []
    try:
        for event in recording.events:
            if event.kind == "call":
                replay.call(event)
            else:
                replay.end(event)
    except _Cut:
        replay.close_all()
        cut.append(f"The recorded tour stops after {MAX_STOPS} stops, so it does not show every call.")
    still_open = replay.still_open()
    if still_open:
        calls = "call was" if still_open == 1 else "calls were"
        cut.append(f"The run ended while {still_open} {calls} still running.")
    if not replay.stops:
        cut.insert(0, "Nothing on the map was called.")
    return RecordedTour(
        import_id=recording.import_id,
        recording_id=recording.id,
        start=replay.stops[0].function if replay.stops else "",
        source="trace",
        stops=replay.stops,
        cut=" ".join(cut) or None,
    )
