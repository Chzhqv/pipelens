"""The interface every language adapter implements.

How to add a language
=====================

1. Make a folder `languages/<language>/` with an `adapter.py` that defines a class
   subclassing `BaseAdapter` (it gives safe defaults for the optional parts).
2. Add one line for an instance of it to `ADAPTERS` in `languages/__init__.py`.

What to set and implement (the rest is shared and needs no change):

`name`                 The adapter's name, e.g. "typescript". Used as the key of its manifests.
`id_tag`               The tag in fact ids, e.g. "ts". Must be short, without ":". Python
                       alone uses "" (its ids have no tag, so old imports keep their ids).
`extensions`           File suffixes this adapter reads, e.g. {".ts", ".tsx", ".js"}. An
                       extension belongs to exactly one adapter.
`skip_dirs`            Extra tool folders to skip anywhere in the tree, e.g. {".next"}.
`test_dirs`            Test folders, skipped unless the user asks for tests, e.g. {"__tests__"}.
`is_test_file(rel)`    True for test files outside test folders (e.g. "*.spec.ts"); skipped
                       silently unless the user asks for tests.
`skip_file(rel, head)` A reason to skip a file (minified, generated, ...) or None. `head` is
                       the first HEAD_BYTES bytes. Each reason becomes a "file_skipped" warning.
`language_of(file)`    The language of one file, e.g. "javascript" for ".js" in the
                       TypeScript adapter. Default: `name`.
`read_manifests(project)`  Read pyproject.toml / package.json / Cargo.toml ... with
                       `project.root` and `resolve_inside` (never outside the project).
                       Return a `Manifests` (subclass it to keep more).
`parse_file(project, manifests, file, out)`  Add the file's `ModuleFact`, `ClassFact`s,
                       `FunctionFact`s (with their `CallSite`s) and `ExternalCall`s to
                       `out`. Problems become `out.warnings`; never raise for bad code.
`link(project, manifests, out)`  After all files: rewrite `CallSite.targets` of this
                       language's functions into the dotted names the index knows
                       (re-exports, path aliases). Default: nothing to do.
`entry_points(manifests, out, index)`  {function id: [reasons]} for this language's
                       functions only. `index.resolve(dotted, via)` and
                       `index.resolve_site(site)` find function ids.
`file_imports(project, manifests, out)`  Optional: `FileImport(file, target, line)` for each project
                       file this language's files import. Default: none known.
`is_public(function)`  For the "no entry points" fallback: may an outside caller use it?
`llm_http`             The adapter's `CallTable` of LLM and HTTP client patterns;
                       `match_dotted(llm_http, dotted)` matches a resolved callee name.
`read_text(path)`      The text of a source file for line numbers (default: UTF-8, bad
                       bytes replaced). Line numbers are 1-based everywhere.

Ids. Use `fact_id(kind, tag, file, qualname)`: "fn:ts:src/api/chat.ts:ChatService.send",
"cls:ts:...", "mod:ts:src/api/chat.ts". Calls to LLM/HTTP APIs get
"call:<function id without 'fn:'>#<n>". Two facts with one id get "~2", "~3" (done for you).

Calls. A `CallSite` the adapter cannot resolve is kept with no targets and
`via="unresolved"`: no edge is drawn. Never guess.

Never run or install anything: adapters only read files.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from pipelens.importer.facts import (
    CallKind,
    CallSite,
    ClassFact,
    ExternalCall,
    FileImport,
    FunctionFact,
    ImportNote,
    ModuleFact,
)

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject
    from pipelens.importer.graph import FunctionIndex

HEAD_BYTES = 4096
MAX_MANIFEST_BYTES = 1_000_000


@dataclass
class Manifests:
    """What an adapter read from its project files. Adapters may subclass it."""

    scripts: dict[str, str] = field(default_factory=dict)  # command name -> target, as written


@dataclass
class ParsedProject:
    """Every fact in the project, before pruning to what is reachable."""

    name: str
    modules: list[ModuleFact] = field(default_factory=list)
    classes: list[ClassFact] = field(default_factory=list)
    functions: list[FunctionFact] = field(default_factory=list)
    external_calls: list[ExternalCall] = field(default_factory=list)
    warnings: list[ImportNote] = field(default_factory=list)
    manifests: dict[str, Manifests] = field(default_factory=dict)  # adapter name -> its manifests


# --------------------------------------------------------------------------- LLM / HTTP tables


@dataclass(frozen=True)
class ClientPattern:
    """A method called on an object made by a client class."""

    library: str
    kind: CallKind
    is_client: Callable[[str], bool]  # takes the dotted class name
    methods: frozenset[str]


@dataclass(frozen=True)
class Match:
    library: str
    kind: CallKind
    api: str


@dataclass(frozen=True)
class CallTable:
    """One adapter's LLM and HTTP patterns."""

    clients: tuple[ClientPattern, ...] = ()
    functions: dict[str, tuple[str, CallKind]] = field(default_factory=dict)  # dotted name -> (library, kind)


def match_dotted(table: CallTable, dotted: str) -> Match | None:
    """Is this dotted callee name an LLM or HTTP call of the table?"""
    if dotted in table.functions:
        library, kind = table.functions[dotted]
        return Match(library, kind, dotted.split(".", 1)[1])
    parts = dotted.split(".")
    for split in range(1, len(parts)):
        cls, method = ".".join(parts[:split]), ".".join(parts[split:])
        for pattern in table.clients:
            if method in pattern.methods and pattern.is_client(cls):
                return Match(pattern.library, pattern.kind, method)
    return None


# --------------------------------------------------------------------------- ids


def fact_id(kind: str, tag: str, file: str, qualname: str | None = None) -> str:
    """An id for a language with a tag: 'fn:ts:src/a.ts:Foo.send', 'mod:ts:src/a.ts'."""
    base = f"{kind}:{tag}:{file}"
    return f"{base}:{qualname}" if qualname else base


# --------------------------------------------------------------------------- the interface


@runtime_checkable
class LanguageAdapter(Protocol):
    name: str
    id_tag: str
    extensions: frozenset[str]
    skip_dirs: frozenset[str]
    test_dirs: frozenset[str]
    llm_http: CallTable

    def language_of(self, file: str) -> str: ...

    def is_test_file(self, rel_path: str) -> bool: ...

    def skip_file(self, rel_path: str, head: bytes) -> str | None: ...

    def read_manifests(self, project: FetchedProject) -> Manifests: ...

    def parse_file(self, project: FetchedProject, manifests: Manifests, file: str, out: ParsedProject) -> None: ...

    def link(self, project: FetchedProject, manifests: Manifests, out: ParsedProject) -> None: ...

    def entry_points(self, manifests: Manifests, out: ParsedProject, index: FunctionIndex) -> dict[str, list[str]]: ...

    def is_public(self, function: FunctionFact) -> bool: ...

    def file_imports(self, project: FetchedProject, manifests: Manifests, out: ParsedProject) -> list[FileImport]: ...

    def check_types(self, project: FetchedProject, manifests: Manifests, out: ParsedProject) -> list[ImportNote]: ...

    def read_text(self, path: Path) -> str: ...


class BaseAdapter:
    """Defaults for the optional parts of `LanguageAdapter`. Subclass it."""

    name: str = ""
    id_tag: str = ""
    extensions: frozenset[str] = frozenset()
    skip_dirs: frozenset[str] = frozenset()
    test_dirs: frozenset[str] = frozenset()
    llm_http: CallTable = CallTable()

    def language_of(self, file: str) -> str:
        return self.name

    def is_test_file(self, rel_path: str) -> bool:
        return False

    def skip_file(self, rel_path: str, head: bytes) -> str | None:
        return None

    def read_manifests(self, project: FetchedProject) -> Manifests:
        return Manifests()

    def parse_file(self, project: FetchedProject, manifests: Manifests, file: str, out: ParsedProject) -> None:
        raise NotImplementedError

    def link(self, project: FetchedProject, manifests: Manifests, out: ParsedProject) -> None:
        return None

    def entry_points(self, manifests: Manifests, out: ParsedProject, index: FunctionIndex) -> dict[str, list[str]]:
        return {}

    def is_public(self, function: FunctionFact) -> bool:
        return function.kind != "module"

    def file_imports(self, project: FetchedProject, manifests: Manifests, out: ParsedProject) -> list[FileImport]:
        """Which project file each file imports, with the line. Default: none known."""
        return []

    def check_types(self, project: FetchedProject, manifests: Manifests, out: ParsedProject) -> list[ImportNote]:
        """Ask a real type tool about the calls and apply its answers to `out`. Default: no such tool.

        Runs after linking and unique ids, only when the import asks for it. A failure is a warning in the
        returned list, never an exception."""
        return []

    def read_text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8", errors="replace")


def read_inside(root: Path, rel: str) -> str | None:
    """A text file inside the project, or None.

    Like `source.resolve_inside`, but for manifest files (package.json, Cargo.toml, ...): refused if the path leaves the
    project (`..`, an absolute path) or goes through a symlink; also refused if too big.
    """
    try:
        base = root.resolve()
        joined = Path(os.path.normpath(base / rel))
        path = joined.resolve()
    except (OSError, ValueError, RuntimeError):
        return None
    if not path.is_relative_to(base) or path != joined:  # outside, or through a symlink
        return None
    try:
        if not path.is_file() or path.stat().st_size > MAX_MANIFEST_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def unresolved_call(text: str, line: int) -> CallSite:
    """A call parsing cannot follow: kept, but it draws no edge."""
    return CallSite(text=text, line=line, via="unresolved", targets=[])
