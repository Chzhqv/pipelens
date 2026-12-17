"""Steps 5 and 6: find entry points, build the call graph, keep what is reachable.

This part is shared by all languages. Which functions are entry points, and
which count as public, comes from each language's adapter.

Confidence of an edge:
    exact    a name, an import, or self.method of the same class
    likely   a method on a variable whose class we saw, or an inherited method
    unknown  a getattr() guess
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from pipelens.importer import languages
from pipelens.importer.facts import (
    CallEdge,
    CallSite,
    Confidence,
    FactGraph,
    FileImport,
    FunctionFact,
    ProjectFacts,
    Root,
)
from pipelens.importer.languages.base import ParsedProject


@dataclass
class Analysis:
    """The call graph of the whole project and what the entry points reach."""

    index: "FunctionIndex"
    edges: list[CallEdge]
    roots: dict[str, list[str]]
    no_entry_points: bool
    keep: set[str]


def analyse(parsed: ParsedProject) -> Analysis:
    """Edges, entry points and the set of reachable functions. Shared by the map and the whole-project facts."""
    index = FunctionIndex(parsed)
    edges = _build_edges(parsed, index)
    roots = _find_entry_points(parsed, index)
    no_entry_points = not roots
    if no_entry_points:
        roots = {f.id: ["public function"] for f in parsed.functions if _is_public(f)}
    _add_script_roots(parsed, roots)
    return Analysis(index, edges, roots, no_entry_points, _reachable(set(roots), edges))


def build_fact_graph(parsed: ParsedProject, found: Analysis | None = None) -> FactGraph:
    """Turn all parsed facts into the graph of what the project can reach. `found`: the result of `analyse`, if at hand."""
    found = found or analyse(parsed)
    edges, roots, no_entry_points, keep = found.edges, found.roots, found.no_entry_points, found.keep

    functions = [f for f in parsed.functions if f.id in keep]
    return FactGraph(
        project=parsed.name,
        modules=parsed.modules,
        classes=parsed.classes,
        functions=functions,
        external_calls=[c for c in parsed.external_calls if c.function in keep],
        edges=[e for e in edges if e.caller in keep],
        roots=[Root(function=f.id, reasons=roots[f.id]) for f in functions if f.id in roots],
        no_entry_points=no_entry_points,
        warnings=parsed.warnings,
    )


def build_project_facts(
    parsed: ParsedProject, files: list[str], file_imports: list[FileImport], found: Analysis | None = None
) -> ProjectFacts:
    """All parsed facts of the project, with which functions the map reaches and how their calls were linked."""
    found = found or analyse(parsed)
    return ProjectFacts(
        project=parsed.name,
        files=sorted(files),
        modules=parsed.modules,
        classes=parsed.classes,
        functions=parsed.functions,
        external_calls=parsed.external_calls,
        edges=found.edges,
        roots=[Root(function=f.id, reasons=found.roots[f.id]) for f in parsed.functions if f.id in found.roots],
        reachable=[f.id for f in parsed.functions if f.id in found.keep],
        file_imports=sorted(file_imports, key=lambda i: (i.file, i.line, i.target, i.text)),
        no_entry_points=found.no_entry_points,
        warnings=parsed.warnings,
    )


class FunctionIndex:
    """Looks up functions and classes by their dotted name."""

    def __init__(self, parsed: ParsedProject):
        self.functions = {f.id.removeprefix("fn:"): f.id for f in parsed.functions}
        self.classes = {c.id.removeprefix("cls:"): c for c in parsed.classes}

    def resolve(self, dotted: str, via: str) -> tuple[str, Confidence] | None:
        """The function a dotted name means, or None if it is not in the project."""
        if via == "unresolved":
            return None
        sure: Confidence = "likely" if via == "typed" else "exact"  # "checked" (the compiler is sure) is exact
        if via == "dynamic":
            sure = "unknown"
        if dotted in self.functions:
            return self.functions[dotted], sure
        if dotted in self.classes:  # Foo() runs Foo.__init__
            return self.resolve(f"{dotted}.__init__", via)
        cls, _, method = dotted.rpartition(".")
        inherited = self._inherited(cls, method, seen=set())
        return (inherited, "likely") if inherited else None

    def _inherited(self, cls: str, method: str, seen: set[str]) -> str | None:
        """Search the base classes of `cls` for `method`."""
        if cls not in self.classes or cls in seen:
            return None
        seen.add(cls)
        for base in self.classes[cls].bases:
            found = self.functions.get(f"{base}.{method}") or self._inherited(base, method, seen)
            if found:
                return found
        return None

    def resolve_site(self, site: CallSite) -> list[tuple[str, Confidence]]:
        found = [self.resolve(target, site.via) for target in site.targets]
        return [f for f in found if f]


def _build_edges(parsed: ParsedProject, index: FunctionIndex) -> list[CallEdge]:
    edges: list[CallEdge] = []
    seen: set[tuple[str, str, int]] = set()
    for function in parsed.functions:
        for site in function.calls:
            for callee, confidence in index.resolve_site(site):
                key = (function.id, callee, site.line)
                if key not in seen:
                    seen.add(key)
                    edges.append(
                        CallEdge(
                            caller=function.id,
                            callee=callee,
                            line=site.line,
                            text=site.text,
                            confidence=confidence,
                        )
                    )
    return edges


def _find_entry_points(parsed: ParsedProject, index: FunctionIndex) -> dict[str, list[str]]:
    """Function id -> why it is an entry point, from every adapter whose files were parsed."""
    roots: dict[str, list[str]] = {}
    for adapter in languages.adapters():
        if adapter.name not in parsed.manifests:
            continue
        for function_id, reasons in adapter.entry_points(parsed.manifests[adapter.name], parsed, index).items():
            known = roots.setdefault(function_id, [])
            known += [reason for reason in reasons if reason not in known]
    return roots


def _is_public(function: FunctionFact) -> bool:
    """Asks the function's language adapter. Top-level code is never public."""
    adapter = languages.adapter_for(function.file)
    return function.kind != "module" and adapter is not None and adapter.is_public(function)


def _add_script_roots(parsed: ParsedProject, roots: dict[str, list[str]]) -> None:
    """Top-level code that calls an API runs on its own, so it is always shown."""
    for function in parsed.functions:
        if function.kind == "module":
            roots.setdefault(function.id, []).append("top-level API call")


def _reachable(start: set[str], edges: list[CallEdge]) -> set[str]:
    callees: dict[str, list[str]] = {}
    for edge in edges:
        callees.setdefault(edge.caller, []).append(edge.callee)
    seen = set(start)
    queue = deque(start)
    while queue:
        for callee in callees.get(queue.popleft(), []):
            if callee not in seen:
                seen.add(callee)
                queue.append(callee)
    return seen
