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

    code: Literal["syntax_error", "file_skipped", "naming", "empty", "types"]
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
    via: Literal["name", "self", "typed", "dynamic", "checked", "unresolved"] = Field(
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


class Branch(BaseModel):
    """One way through a choice."""

    labels: list[str] = Field(default_factory=list, description="The names that lead here; empty for default / else / _.")
    line: int = Field(description="First line of the branch, with its `case`.")
    end_line: int


class Choice(BaseModel):
    """The code goes one of several ways, by a name."""

    on: str = Field(description="The value that is compared, as written, e.g. 'parsed.kind'.")
    line: int
    end_line: int
    branches: list[Branch]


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
    choices: list[Choice] = Field(default_factory=list, description="Where the code goes one of several ways, by a name.")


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


class FileImport(BaseModel):
    """`file` imports the project file `target`, written on `line` of `file`."""

    file: str
    target: str
    line: int
    text: str = Field(default="", description="The import as written, e.g. './bot.js'.")


class ProjectFacts(BaseModel):
    """Everything parsed in the whole project, not only what the map reaches.

    `FactGraph` stays the pruned view the map is built from. Same input, same bytes: every list has a fixed order
    (source order, files sorted) and nothing here holds a time or an absolute path.
    """

    project: str
    files: list[str] = Field(description="Every source file that was parsed, sorted.")
    modules: list[ModuleFact]
    classes: list[ClassFact]
    functions: list[FunctionFact] = Field(description="Every function with all its call sites, also the ones that were not traced.")
    external_calls: list[ExternalCall]
    edges: list[CallEdge] = Field(description="Every call edge, also from functions the map does not reach.")
    roots: list[Root]
    reachable: list[str] = Field(description="Ids of the functions on the map, in source order.")
    file_imports: list[FileImport]
    no_entry_points: bool = False
    warnings: list[ImportNote] = Field(default_factory=list)

    def to_json(self) -> str:
        return self.model_dump_json(indent=2) + "\n"
