"""Steps 5 and 6: find entry points, build the call graph, keep what is reachable.

Confidence of an edge:
    exact    a name, an import, or self.method of the same class
    likely   a method on a variable whose class we saw, or an inherited method
    unknown  a getattr() guess
"""

from __future__ import annotations

import re
from collections import deque

from pipelens.importer.facts import CallEdge, CallSite, Confidence, FactGraph, FunctionFact, Root
from pipelens.importer.parse import ParsedProject

ROUTE_DECORATOR = re.compile(r"^[\w.]+\.(get|post|put|delete|patch|head|options|route|websocket|api_route)\(")
COMMAND_DECORATOR = re.compile(r"^[\w.]+\.(command|group)(\(|$)")
WEB_FRAMEWORKS = {"fastapi", "flask", "starlette", "quart", "sanic"}
CLI_FRAMEWORKS = {"click", "typer"}


def build_fact_graph(parsed: ParsedProject) -> FactGraph:
    """Turn all parsed facts into the graph of what the project can reach."""
    index = _Index(parsed)
    edges = _build_edges(parsed, index)
    roots = _find_entry_points(parsed, index)
    no_entry_points = not roots
    if no_entry_points:
        roots = {f.id: ["public function"] for f in parsed.functions if _is_public(f)}
    _add_script_roots(parsed, roots)
    keep = _reachable(set(roots), edges)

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


class _Index:
    """Looks up functions and classes by their dotted name."""

    def __init__(self, parsed: ParsedProject):
        self.functions = {f.id.removeprefix("fn:"): f.id for f in parsed.functions}
        self.classes = {c.id.removeprefix("cls:"): c for c in parsed.classes}

    def resolve(self, dotted: str, via: str) -> tuple[str, Confidence] | None:
        """The function a dotted name means, or None if it is not in the project."""
        sure: Confidence = "likely" if via == "typed" else "exact"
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


def _build_edges(parsed: ParsedProject, index: _Index) -> list[CallEdge]:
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


def _find_entry_points(parsed: ParsedProject, index: _Index) -> dict[str, list[str]]:
    """Function id -> why it is an entry point (PLAN.md 4.1 step 5)."""
    roots: dict[str, list[str]] = {}

    def add(function_id: str, reason: str) -> None:
        if reason not in roots.setdefault(function_id, []):
            roots[function_id].append(reason)

    for name, target in parsed.scripts.items():
        dotted = target.split("[")[0].strip().replace(":", ".")
        found = index.resolve(dotted, "name")
        if found:
            add(found[0], f"project script '{name}'")

    for module in parsed.modules:
        for site in module.entry_calls:
            for function_id, _ in index.resolve_site(site):
                add(function_id, f"run by {module.file} as a script")

    frameworks = {m.name: {target.split(".")[0] for target in m.imports.values()} for m in parsed.modules}
    for function in parsed.functions:
        used = frameworks.get(function.module, set())
        if used & WEB_FRAMEWORKS and any(ROUTE_DECORATOR.match(d) for d in function.decorators):
            add(function.id, "web route")
        if used & CLI_FRAMEWORKS and any(COMMAND_DECORATOR.match(d) for d in function.decorators):
            add(function.id, "command line command")
        if function.kind == "function" and function.qualname == "main":
            add(function.id, "main() function")
    return roots


def _is_public(function: FunctionFact) -> bool:
    """No part of the module path or the qualified name starts with '_'."""
    parts = function.module.split(".") + function.qualname.split(".")
    return function.kind != "module" and not any(part.startswith("_") for part in parts)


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
