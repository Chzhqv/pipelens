"""The facts the importer finds by parsing.

Everything here comes from parsing (`ast` for Python). Nothing is guessed by an LLM.

Ids are built from names, so the same code always gives the same ids. Python:
    mod:<module>                    a module
    cls:<module>.<qualname>         a class
    fn:<module>.<qualname>          a function or method
    call:<module>.<qualname>#<n>    the n-th LLM/HTTP call inside that function

Other languages put a tag and the file path first, e.g. `fn:ts:src/api/chat.ts:ChatService.send`
(see `languages/base.py`). A Python module name cannot contain ":", so ids never collide.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CallKind = Literal["llm_call", "http_call"]
Confidence = Literal["exact", "likely", "unknown"]


class ImportNote(BaseModel):
    """A problem that did not stop the import (e.g. one file has a syntax error)."""

    code: Literal["syntax_error", "file_skipped", "naming", "empty"]
    message: str
    file: str | None = None
    line: int | None = None

    def __str__(self) -> str:
        where = self.file or ""
        if self.file and self.line:
            where += f":{self.line}"
        return f"{where}: {self.message}" if where else self.message


class CallSite(BaseModel):
    """One call written in the code."""

    text: str = Field(description="The callee as written, e.g. 'client.messages.create'.")
    line: int
    targets: list[str] = Field(
        default_factory=list, description="Dotted names this call may point to. Empty if we cannot tell."
    )
    via: Literal["name", "self", "typed", "dynamic", "unresolved"] = Field(
        default="name",
        description="How the target was worked out: a plain name or import, self.method, "
        "a variable whose class we saw, or a getattr() guess. 'unresolved': parsing cannot "
        "tell (no targets, no edge).",
    )


class ModuleFact(BaseModel):
    id: str
    name: str
    file: str
    docstring: str = ""
    imports: dict[str, str] = Field(default_factory=dict, description="Local alias -> dotted name.")
    entry_calls: list[CallSite] = Field(
        default_factory=list, description="Calls under `if __name__ == '__main__':` (or all of __main__.py)."
    )


class ClassFact(BaseModel):
    id: str
    module: str
    qualname: str
    bases: list[str] = Field(default_factory=list)
    docstring: str = ""
    file: str
    line: int
    end_line: int


class FunctionFact(BaseModel):
    """A function, a method, or the top-level code of a script (kind 'module')."""

    id: str
    module: str
    qualname: str
    name: str
    kind: Literal["function", "method", "module"] = "function"
    args: list[str] = Field(default_factory=list)
    optional_args: list[str] = Field(default_factory=list, description="Parameters that have a default.")
    docstring: str = ""
    decorators: list[str] = Field(default_factory=list)
    is_async: bool = False
    file: str
    line: int
    end_line: int
    calls: list[CallSite] = Field(default_factory=list)


class ExternalCall(BaseModel):
    """A call to an LLM library or an HTTP library."""

    id: str
    kind: CallKind
    library: str
    api: str
    function: str = Field(description="Id of the function the call is written in.")
    file: str
    line: int
    end_line: int
    kwargs: dict[str, str] = Field(default_factory=dict, description="Arguments that were literal values.")


class CallEdge(BaseModel):
    """`caller` calls `callee` (both are function ids)."""

    caller: str
    callee: str
    line: int
    text: str
    confidence: Confidence


class Root(BaseModel):
    """A function the map starts from."""

    function: str
    reasons: list[str]


class FactGraph(BaseModel):
    """The result of parsing: only what is reachable from the roots."""

    project: str
    modules: list[ModuleFact]
    classes: list[ClassFact]
    functions: list[FunctionFact]
    external_calls: list[ExternalCall]
    edges: list[CallEdge]
    roots: list[Root]
    no_entry_points: bool = False
    warnings: list[ImportNote] = Field(default_factory=list)

    def to_json(self) -> str:
        """Same input, same bytes: lists keep source order and dicts are sorted when built."""
        return self.model_dump_json(indent=2) + "\n"
