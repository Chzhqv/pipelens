"""Step 5 for Python: entry points, and which functions count as public.

An entry point is a function that starts work on its own: a project script in
pyproject.toml, a call under `if __name__ == "__main__":`, a web route or command
of a known framework, or a top-level `main()`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from pipelens.importer.facts import FunctionFact
from pipelens.importer.languages.base import Manifests, ParsedProject

if TYPE_CHECKING:
    from pipelens.importer.graph import FunctionIndex
    from pipelens.importer.languages.python.routes import RouteTable

ROUTE_DECORATOR = re.compile(r"^[\w.]+\.(get|post|put|delete|patch|head|options|route|websocket|api_route)\(")
COMMAND_DECORATOR = re.compile(r"^[\w.]+\.(command|group)(\(|$)")
WEB_FRAMEWORKS = {"fastapi", "flask", "starlette", "quart", "sanic"}
CLI_FRAMEWORKS = {"click", "typer"}


def find_entry_points(
    manifests: Manifests,
    routes: RouteTable,
    parsed: ParsedProject,
    index: FunctionIndex,
    is_python: Callable[[str], bool],
) -> dict[str, list[str]]:
    """Function id -> why it is an entry point. Only Python files are looked at."""
    roots: dict[str, list[str]] = {}

    def add(function_id: str, reason: str) -> None:
        if reason not in roots.setdefault(function_id, []):
            roots[function_id].append(reason)

    for name, target in manifests.scripts.items():
        dotted = target.split("[")[0].strip().replace(":", ".")
        found = index.resolve(dotted, "name")
        if found:
            add(found[0], f"project script '{name}'")

    modules = [m for m in parsed.modules if is_python(m.file)]
    for module in modules:
        for site in module.entry_calls:
            for function_id, _ in index.resolve_site(site):
                add(function_id, f"run by {module.file} as a script")

    frameworks = {m.name: {target.split(".")[0] for target in m.imports.values()} for m in modules}
    for function in parsed.functions:
        if not is_python(function.file):
            continue
        used = frameworks.get(function.module, set())
        if used & WEB_FRAMEWORKS and any(ROUTE_DECORATOR.match(d) for d in function.decorators):
            for reason in [f"web route {route}" for route in routes.of(function)] or ["web route"]:
                add(function.id, reason)
        if used & CLI_FRAMEWORKS and any(COMMAND_DECORATOR.match(d) for d in function.decorators):
            add(function.id, "command line command")
        if function.kind == "function" and function.qualname == "main":
            add(function.id, "main() function")
    return roots


def is_public(function: FunctionFact) -> bool:
    """No part of the module path or the qualified name starts with '_'."""
    parts = function.module.split(".") + function.qualname.split(".")
    return function.kind != "module" and not any(part.startswith("_") for part in parts)
