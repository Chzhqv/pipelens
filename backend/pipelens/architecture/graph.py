"""The whole project in one compact answer: what the map, the explorer and the inspector of the interface draw from.

Built on request from the stored ProjectFacts and the architecture. Same input, same bytes: every list keeps the
order of the facts. Things point at each other by their position in a list, never by long ids.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from pipelens.architecture.build import STRENGTH
from pipelens.architecture.models import Architecture
from pipelens.importer import languages
from pipelens.importer.facts import CallKind, ProjectFacts

HIDDEN = -1
DOC_LENGTH = 240


class GraphFile(BaseModel):
    path: str
    part: int = Field(description="Index into architecture.parts; -1 when the file's part is hidden.")
    language: str


class GraphFunction(BaseModel):
    id: str
    name: str = Field(description="The qualified name, e.g. 'ChatService.send'.")
    file: int = Field(description="Index into files.")
    line: int
    end_line: int
    kind: Literal["function", "method", "module"] = Field(description="'module': the top-level code of a file.")
    on_map: bool = Field(description="The flow map shows it.")
    entry: bool = Field(description="The map starts from it.")
    doc: str = Field(description="First sentence of the docstring; empty without one.")


class GraphCalls(BaseModel):
    """Every call edge, as columns of the same length: call n is the n-th item of each."""

    caller: list[int] = Field(description="Index into functions.")
    callee: list[int] = Field(description="Index into functions.")
    line: list[int] = Field(description="Line of the call, in the caller's file.")
    confidence: list[int] = Field(description="0 exact, 1 likely, 2 unknown.")


class GraphExternal(BaseModel):
    """One LLM or HTTP call."""

    function: int = Field(description="Index into functions: where the call is written.")
    kind: CallKind
    library: str
    api: str
    line: int


class ProjectGraph(BaseModel):
    import_id: str
    project: str
    source: str
    architecture: Architecture
    files: list[GraphFile]
    functions: list[GraphFunction] = Field(description="In source order: by file, then as written.")
    calls: GraphCalls
    externals: list[GraphExternal]


def build_project_graph(import_id: str, source: str, facts: ProjectFacts, architecture: Architecture) -> ProjectGraph:
    """`architecture` is the one built from the same `facts`, with the person's edits."""
    file_at = {path: n for n, path in enumerate(facts.files)}
    function_at = {function.id: n for n, function in enumerate(facts.functions)}
    return ProjectGraph(
        import_id=import_id,
        project=facts.project,
        source=source,
        architecture=architecture,
        files=_files(facts, architecture),
        functions=_functions(facts, file_at),
        calls=_calls(facts, function_at),
        externals=[
            GraphExternal(function=function_at[c.function], kind=c.kind, library=c.library, api=c.api, line=c.line)
            for c in facts.external_calls
        ],
    )


def _files(facts: ProjectFacts, architecture: Architecture) -> list[GraphFile]:
    part_of = {path: n for n, part in enumerate(architecture.parts) for path in part.files}
    return [
        GraphFile(path=path, part=part_of.get(path, HIDDEN), language=languages.language_of(path))
        for path in facts.files
    ]


def _functions(facts: ProjectFacts, file_at: dict[str, int]) -> list[GraphFunction]:
    on_map = set(facts.reachable)
    entries = {root.function for root in facts.roots}
    return [
        GraphFunction(
            id=f.id,
            name=f.qualname,
            file=file_at[f.file],
            line=f.line,
            end_line=f.end_line,
            kind=f.kind,
            on_map=f.id in on_map,
            entry=f.id in entries,
            doc=first_sentence(f.docstring),
        )
        for f in facts.functions
    ]


def first_sentence(text: str) -> str:
    """What a docstring says first, also when the sentence goes over several lines. At most DOC_LENGTH characters."""
    paragraph = " ".join(text.strip().partition("\n\n")[0].split())
    sentence = re.split(r"(?<=[.!?])\s", paragraph, maxsplit=1)[0]
    return sentence if len(sentence) <= DOC_LENGTH else sentence[: DOC_LENGTH - 1].rstrip() + "…"


def _calls(facts: ProjectFacts, function_at: dict[str, int]) -> GraphCalls:
    return GraphCalls(
        caller=[function_at[e.caller] for e in facts.edges],
        callee=[function_at[e.callee] for e in facts.edges],
        line=[e.line for e in facts.edges],
        confidence=[STRENGTH[e.confidence] for e in facts.edges],
    )
