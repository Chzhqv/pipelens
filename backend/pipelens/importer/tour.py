"""The walkthrough: the order in which the code would call things, worked out by reading.

Nothing is run. A tour is built only from the stored FactGraph and the map flow,
and it is a guess: every call in a function is shown in line order, whichever
branch would really run, unless one task is asked for (`tasks.py`). See plans
"walkthrough, stage 1", sections 2 and 3.

Same input, same bytes: only lists and insertion-ordered dicts are used, and ties
are broken by line, then by the order in the FactGraph.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from pipelens.flow.schema import Flow, StepNode
from pipelens.importer.facts import CallEdge, Confidence, ExternalCall, FactGraph, FunctionFact
from pipelens.importer.tasks import Asked, TaskFinder, TaskPlan, TourTask

MAX_STOPS = 400
MAX_DEPTH = 40


class TourStop(BaseModel):
    """One step of the walkthrough. The dot moves, or stays, once per stop."""

    n: int = Field(description="1, 2, 3...")
    kind: Literal["enter", "external", "return"]
    function: str = Field(description="Fact id of the function we are in after this stop.")
    node_id: str = Field(description="The map box (step) that holds that function.")
    from_node_id: str | None = Field(description="Box we came from; None for the first stop.")
    edge_id: str | None = Field(description="Map edge the dot travels on; None when both functions share a box.")
    backwards: bool = Field(description="True for 'return': the dot travels the edge target -> source.")
    file: str
    line: int = Field(description="Line to mark: the call site, or the function's first line for stop 1.")
    depth: int = Field(description="Call depth, 0 for the start.")
    confidence: Confidence = Field(description="From the call edge.")
    option: tuple[int, int] | None = Field(
        description="(2, 3) = second of three possible targets of one call."
    )
    seen_at: int | None = Field(
        description="This function was already walked (or is still running) from stop N, so it is not walked again."
    )
    text: str = Field(description="One plain sentence.")


class Tour(BaseModel):
    """A walkthrough from one starting function. Built on request, never stored."""

    import_id: str
    start: str = Field(description="Function id.")
    source: Literal["static"] = Field(description="'static' = worked out by reading the code.")
    stops: list[TourStop]
    cut: str | None = Field(description="Why the tour was shortened, if it was.")
    task: str | None = Field(default=None, description="Label of the one task that is shown; None for the whole tour.")


class TourStart(BaseModel):
    """A function a tour can start from."""

    function: str
    node_id: str
    label: str = Field(description="e.g. 'main (support_bot/main.py)'.")
    reasons: list[str] = Field(description="Why it is an entry point; empty for other functions.")
    tasks: list[TourTask] = Field(default_factory=list, description="What it can be asked to do; a tour can show one.")
    route: str | None = Field(default=None, description="e.g. 'GET /imports/{import_id}' for a web route.")


class UnknownStart(Exception):
    """The start is not a function of the graph (or has no box on the map)."""


class UnknownTask(Exception):
    """The start has no such task."""


class _Cut(Exception):
    """A limit was hit; the walk unwinds and closes every open call."""


def list_starts(graph: FactGraph, flow: Flow) -> list[TourStart]:
    """The FactGraph roots first, then every other function in the map, by file and line."""
    index = _Index(graph, flow)
    starts: list[TourStart] = []
    taken: dict[str, bool] = {}
    for root in graph.roots:
        function = index.functions.get(root.function)
        if function is None or function.id not in index.box or function.id in taken:
            continue
        taken[function.id] = True
        starts.append(_start(index, function, list(root.reasons)))
    order = {function.id: number for number, function in enumerate(graph.functions)}
    others = [f for f in graph.functions if f.id in index.box and f.id not in taken]
    others.sort(key=lambda f: (f.file, f.line, order[f.id]))
    starts += [_start(index, function, []) for function in others]
    return starts


def build_tour(graph: FactGraph, flow: Flow, start: str, task: str | None = None) -> Tour:
    """Walk the call graph depth first from `start`, all of it or only one task. Raises UnknownStart, UnknownTask."""
    index = _Index(graph, flow)
    if start not in index.functions or start not in index.box:
        raise UnknownStart(f"'{start}' is not a function of this map.")
    plan = index.finder.plan(start, task) if task is not None else None
    if task is not None and plan is None:
        raise UnknownTask(f"'{task}' is not a task of '{start}'.")
    walk = _Walk(index, plan)
    cut = walk.run(index.functions[start])
    return Tour(
        import_id=flow.meta.import_id or "",
        start=start,
        source="static",
        stops=walk.stops,
        cut=cut,
        task=plan.task.label if plan else None,
    )


# --------------------------------------------------------------------------- internals


class _Index:
    """The graph and the map, looked up by id."""

    def __init__(self, graph: FactGraph, flow: Flow):
        self.functions: dict[str, FunctionFact] = {f.id: f for f in graph.functions}
        self.edges: dict[str, list[CallEdge]] = {}
        for edge in graph.edges:
            self.edges.setdefault(edge.caller, []).append(edge)
        self.external: dict[str, list[ExternalCall]] = {}
        for call in graph.external_calls:
            self.external.setdefault(call.function, []).append(call)
        self.box: dict[str, str] = {}
        self.summary: dict[str, str] = {}
        for node in flow.nodes:
            if isinstance(node, StepNode):
                self.summary[node.id] = node.settings.summary
                for fact_id in node.settings.fact_ids:
                    self.box.setdefault(fact_id, node.id)
        self.edge_ids: dict[tuple[str, str], str] = {}
        for edge in flow.edges:
            if edge.kind == "calls":
                self.edge_ids.setdefault((edge.source, edge.target), edge.id)
        self._calls: dict[str, list[_Call]] = {}
        self.finder = TaskFinder(self.functions, self.calls_on_map, {root.function for root in graph.roots})

    def calls_in(self, function_id: str) -> list[_Call]:
        if function_id not in self._calls:
            self._calls[function_id] = _calls_in(self, function_id)
        return self._calls[function_id]

    def calls_on_map(self, function_id: str) -> list[tuple[int, str]]:
        """(line, function called), in line order."""
        return [(call.line, edge.callee) for call in self.calls_in(function_id) for edge in call.edges or []]


@dataclass
class _Call:
    """One call written in a function: several edges when it may go to several functions."""

    line: int
    edges: list[CallEdge] | None = None
    external: ExternalCall | None = None


@dataclass
class _Frame:
    function: FunctionFact
    entered_at: int


def _calls_in(index: _Index, function_id: str) -> list[_Call]:
    """Call edges and LLM/HTTP calls together, sorted by line (edges first on a tie, then FactGraph order)."""
    items: list[tuple[int, int, int, _Call]] = []
    groups: dict[tuple[int, str], _Call] = {}
    for number, edge in enumerate(index.edges.get(function_id, [])):
        if edge.callee not in index.functions or edge.callee not in index.box:
            continue  # nothing on the map to show
        key = (edge.line, edge.text)
        if key in groups and groups[key].edges is not None:
            groups[key].edges.append(edge)
            continue
        groups[key] = _Call(line=edge.line, edges=[edge])
        items.append((edge.line, 0, number, groups[key]))
    for number, call in enumerate(index.external.get(function_id, [])):
        items.append((call.line, 1, number, _Call(line=call.line, external=call)))
    items.sort(key=lambda item: item[:3])
    return [item[3] for item in items]


class _Walk:
    def __init__(self, index: _Index, plan: TaskPlan | None = None):
        self.index = index
        self.plan = plan
        self.left_out = 0  # calls that do not belong to the task
        self.partial: set[str] = set()  # functions walked with calls left out somewhere below them
        self.stops: list[TourStop] = []
        self.walked: dict[str, int] = {}  # function id -> stop where it was first entered
        self.stack: list[_Frame] = []

    def run(self, start: FunctionFact) -> str | None:
        box = self.index.box[start.id]
        doc = _first_line(start.docstring) or self.index.summary.get(box, "").strip()
        asked = self.plan.start if self.plan else Asked()
        self.stack.append(_Frame(start, 1))
        self._add(
            kind="enter",
            function=start,
            from_node_id=None,
            edge_id=None,
            backwards=False,
            file=start.file,
            line=start.line,
            confidence="exact",
            option=None,
            seen_at=None,
            text=_join(f"Start: {_code(start)}.", doc, self._note(start, asked)),
        )
        self.walked[start.id] = 1
        try:
            self._walk(start, asked)
        except _Cut as cut:
            return str(cut)
        return None

    def _depth(self) -> int:
        return len(self.stack) - 1

    def _room(self, extra: int, depth_after: int) -> None:
        """Make sure `extra` more stops still leave room for the returns of every open call."""
        if len(self.stops) + extra + depth_after > MAX_STOPS:
            raise _Cut(f"The walkthrough stops after {MAX_STOPS} stops, so it does not show every call.")

    def _note(self, function: FunctionFact, asked: Asked) -> str:
        """What this function's stop says about calls that are left out."""
        if self.plan is None:
            return ""
        return self.plan.note(function, [call.line for call in self.index.calls_in(function.id)], asked)

    def _walk(self, function: FunctionFact, asked: Asked) -> None:
        for call in self.index.calls_in(function.id):
            inside = asked
            if self.plan is not None:
                step = self.plan.step(function, call.line, asked)
                inside = step.asked
                if not step.shown:
                    self.left_out += 1
                    continue
            if call.external is not None:
                self._external(function, call.external)
                continue
            edges = call.edges or []
            for number, edge in enumerate(edges, 1):
                option = (number, len(edges)) if len(edges) > 1 else None
                self._call(function, edge, option, inside)

    def _external(self, function: FunctionFact, call: ExternalCall) -> None:
        self._room(1, self._depth())
        box = self.index.box[function.id]
        self._add(
            kind="external",
            function=function,
            from_node_id=box,
            edge_id=None,
            backwards=False,
            file=call.file,
            line=call.line,
            confidence="exact",
            option=None,
            seen_at=None,
            text=f"{_code(function)} calls {_describe(call)}.",
        )

    def _call(self, caller: FunctionFact, edge: CallEdge, option: tuple[int, int] | None, asked: Asked) -> None:
        callee = self.index.functions[edge.callee]
        depth_after = self._depth() + 1
        if depth_after > MAX_DEPTH:
            raise _Cut(f"The walkthrough stops at call depth {MAX_DEPTH}, so it does not show every call.")
        running = next((frame for frame in self.stack if frame.function.id == callee.id), None)
        seen_at = running.entered_at if running else self.walked.get(callee.id)
        if callee.id in self.partial and running is None:
            if asked.labels:
                self.left_out += 1  # shown before with calls left out, so whatever leads here again is partial too
            else:
                seen_at = None  # in the chosen branch everything is walked
        # An enter that is not walked needs its return right after it.
        self._room(2 if seen_at else 1, depth_after if not seen_at else self._depth())
        here, there = self.index.box[caller.id], self.index.box[callee.id]
        edge_id = None if here == there else self.index.edge_ids.get((here, there))
        parts = [f"{_code(caller)} calls {_code(callee)}."]
        if running is not None:
            if callee.id == caller.id:
                parts = [f"{_code(caller)} calls itself again, so it is not walked again."]
            else:
                parts.append(f"It is still running from stop {running.entered_at}, so it is not walked again.")
        elif seen_at:
            parts.append(f"Shown before at stop {seen_at}.")
        else:
            parts += [_first_line(callee.docstring), self._note(callee, asked)]
        if option:
            parts.append(f"One of {option[1]} possible targets.")
        self.stack.append(_Frame(callee, len(self.stops) + 1))
        self._add(
            kind="enter",
            function=callee,
            from_node_id=here,
            edge_id=edge_id,
            backwards=False,
            file=caller.file,
            line=edge.line,
            confidence=edge.confidence,
            option=option,
            seen_at=seen_at,
            text=_join(*parts),
        )
        try:
            if not seen_at:
                self.walked[callee.id] = len(self.stops)
                before = self.left_out
                self._walk(callee, asked)
                if self.left_out > before:
                    self.partial.add(callee.id)
                else:
                    self.partial.discard(callee.id)
        finally:
            # Also on a cut: every open call gets its return.
            self.stack.pop()
            self._add(
                kind="return",
                function=caller,
                from_node_id=there,
                edge_id=edge_id,
                backwards=edge_id is not None,
                file=caller.file,
                line=edge.line,
                confidence=edge.confidence,
                option=None,
                seen_at=None,
                text=f"Back in {_code(caller)}.",
            )

    def _add(self, *, function: FunctionFact, **fields: object) -> None:
        self.stops.append(
            TourStop(
                n=len(self.stops) + 1,
                function=function.id,
                node_id=self.index.box[function.id],
                depth=self._depth(),
                **fields,
            )
        )


def _start(index: _Index, function: FunctionFact, reasons: list[str]) -> TourStart:
    return TourStart(
        function=function.id,
        node_id=index.box[function.id],
        label=f"{_name(function)} ({function.file})",
        reasons=reasons,
        tasks=index.finder.tasks(function.id),
        route=next(filter(None, map(_route, reasons)), None),
    )


def _route(reason: str) -> str | None:
    """'web route GET /users' -> 'GET /users'; None for other reasons and for a route whose path is not known."""
    route = reason.removeprefix("web route ")
    return None if route == reason or route.endswith(" ?") else route


def _name(function: FunctionFact) -> str:
    return f"{function.module} (top-level code)" if function.kind == "module" else function.qualname


def _code(function: FunctionFact) -> str:
    return f"`{_name(function)}`"


def _first_line(text: str) -> str:
    return text.strip().split("\n")[0].strip()


def _join(*parts: str) -> str:
    return " ".join(part for part in parts if part)


def _describe(call: ExternalCall) -> str:
    what = "an LLM" if call.kind == "llm_call" else "an HTTP service"
    details = [call.library, call.api]
    if "model" in call.kwargs:
        details.append(f"model {call.kwargs['model']}")
    return f"{what} ({', '.join(details)})"
