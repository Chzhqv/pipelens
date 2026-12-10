"""Step 8: turn the facts and steps into a read-only map flow.

Edges come only from the call graph. The steps (which may come from an LLM)
only decide which functions share a box.
"""

from __future__ import annotations

from collections import deque

from pipelens.flow.schema import Edge, Flow, FlowMeta, Position, SourceRef, StepKind, StepNode, StepSettings
from pipelens.importer import languages
from pipelens.importer.facts import Confidence, ExternalCall, FactGraph, FunctionFact
from pipelens.importer.name import Step

STRENGTH: dict[Confidence, int] = {"unknown": 0, "likely": 1, "exact": 2}
COLUMN_WIDTH = 300
ROW_HEIGHT = 120


def to_flow(graph: FactGraph, steps: list[Step], import_id: str) -> Flow:
    """Build the map. `steps` must cover each function of the graph exactly once."""
    step_of = {fact_id: f"s_{n}" for n, step in enumerate(steps, 1) for fact_id in step.fact_ids}
    edges = _merge_edges(graph, step_of)
    positions = _positions(graph, [f"s_{n}" for n in range(1, len(steps) + 1)], step_of, edges)
    index = _Index(graph)
    nodes = [_node(index, step, f"s_{n}", positions[f"s_{n}"]) for n, step in enumerate(steps, 1)]
    return Flow(
        id=f"map_{import_id}",
        name=graph.project[:200],
        description=f"Imported map of {graph.project}. Arrows mean 'calls', not data.",
        nodes=nodes,
        edges=edges,
        meta=FlowMeta(mode="map", origin="import", import_id=import_id, best_guess=True),
    )


class _Index:
    """The graph's facts by function id."""

    def __init__(self, graph: FactGraph):
        self.functions = {f.id: f for f in graph.functions}
        self.calls: dict[str, list[ExternalCall]] = {}
        for call in graph.external_calls:
            self.calls.setdefault(call.function, []).append(call)
        # With no entry points every public function is a root, so none is special.
        self.entries = set() if graph.no_entry_points else {r.function for r in graph.roots}


def _node(index: _Index, step: Step, node_id: str, position: Position) -> StepNode:
    members = [index.functions[i] for i in step.fact_ids]
    calls = [c for i in step.fact_ids for c in index.calls.get(i, [])]
    kind = _kind(index, step, calls)
    hint = next((c.kwargs for c in calls if c.kind == kind), {})
    language = languages.language_of(members[0].file) or "python"
    return StepNode(
        id=node_id,
        type="step",
        label=step.title[:200],
        position=position,
        source_refs=[
            SourceRef(file=f.file, line=f.line, end_line=f.end_line, symbol=_symbol(f, language)) for f in members
        ],
        settings=StepSettings(
            kind=kind,
            summary=step.description,
            fact_ids=step.fact_ids + [c.id for c in calls],
            llm_hint=hint,
            language=language,
            unresolved_calls=sum(1 for f in members for site in f.calls if site.via == "unresolved"),
        ),
    )


def _symbol(function: FunctionFact, language: str) -> str:
    """'support_bot.classify.classify_ticket' for Python; 'src/bot.ts:handleTicket' for the others."""
    if language == "python":
        return f"{function.module}.{function.qualname}"
    return f"{function.file}:{function.qualname}"


def _kind(index: _Index, step: Step, calls: list[ExternalCall]) -> StepKind:
    kinds = {c.kind for c in calls}
    if "llm_call" in kinds:
        return "llm_call"
    if "http_call" in kinds:
        return "http_call"
    if index.entries.intersection(step.fact_ids):
        return "entry"
    return "function"


def _merge_edges(graph: FactGraph, step_of: dict[str, str]) -> list[Edge]:
    """One edge per pair of steps, with the weakest confidence. Calls inside a step are hidden."""
    merged: dict[tuple[str, str], Confidence] = {}
    for call in graph.edges:
        pair = (step_of[call.caller], step_of[call.callee])
        if pair[0] == pair[1]:
            continue
        known = merged.get(pair)
        if known is None or STRENGTH[call.confidence] < STRENGTH[known]:
            merged[pair] = call.confidence
    return [
        Edge(id=f"c_{n}", kind="calls", source=source, target=target, confidence=confidence)
        for n, ((source, target), confidence) in enumerate(merged.items(), 1)
    ]


def _positions(
    graph: FactGraph, node_ids: list[str], step_of: dict[str, str], edges: list[Edge]
) -> dict[str, Position]:
    """A rough left-to-right layout by call depth. The frontend lays it out properly."""
    targets: dict[str, list[str]] = {}
    for edge in edges:
        targets.setdefault(edge.source, []).append(edge.target)
    depth = {step_of[root.function]: 0 for root in graph.roots}
    queue = deque(depth)
    while queue:
        current = queue.popleft()
        for target in targets.get(current, []):
            if target not in depth:
                depth[target] = depth[current] + 1
                queue.append(target)
    rows: dict[int, int] = {}
    positions = {}
    for node_id in node_ids:
        column = depth.get(node_id, 0)
        row = rows.get(column, 0)
        rows[column] = row + 1
        positions[node_id] = Position(x=column * COLUMN_WIDTH, y=row * ROW_HEIGHT)
    return positions
