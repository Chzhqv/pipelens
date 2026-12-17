"""The verb and path of Python web routes: `@router.get("/{id}")` on `APIRouter(prefix="/imports")`.

Prefixes are followed through `app.include_router(router, prefix="/api")` and `register_blueprint`, also from
another file, as long as a router is added in one way only. What is not written as plain text gives no path.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass, field

from pipelens.importer.facts import FunctionFact

VERBS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "websocket"})
ANY_VERB = frozenset({"route", "api_route"})  # the verbs stand in `methods=[...]`
ROUTER_CLASSES = frozenset({"APIRouter", "Blueprint"})
MOUNTS = frozenset({"include_router", "register_blueprint"})
MAX_NESTED = 8


@dataclass(frozen=True)
class _Mount:
    owner: str
    prefix: str | None  # None: written in a way we cannot read
    replaces: bool = False  # Flask: the prefix given here wins over the blueprint's own


@dataclass
class RouteTable:
    """What all files say about routers and routes. Routers are known by dotted name, e.g. "shop.api.router"."""

    prefixes: dict[str, str | None] = field(default_factory=dict)
    mounts: dict[str, list[_Mount]] = field(default_factory=dict)
    routes: dict[tuple[str, int], list[tuple[str, str, str]]] = field(default_factory=dict)  # (file, line) of the def

    def of(self, function: FunctionFact) -> list[str]:
        """e.g. ["GET /imports/{import_id}"]; empty when no path was found."""
        found: list[str] = []
        for router, verb, path in self.routes.get((function.file, function.line), []):
            prefix = self._prefix(router, 0)
            if prefix is not None:
                found.append(f"{verb} {_join(prefix, path)}")
        return list(dict.fromkeys(found))

    def _prefix(self, router: str, depth: int) -> str | None:
        own = self.prefixes.get(router, "")
        mounts = list(dict.fromkeys(self.mounts.get(router, [])))
        if own is None or depth > MAX_NESTED or len(mounts) != 1:
            return own
        mount = mounts[0]
        above = self._prefix(mount.owner, depth + 1)
        if above is None or mount.prefix is None:
            return None
        return _join(above, mount.prefix) if mount.replaces else _join(_join(above, mount.prefix), own)


def read_routes(
    tree: ast.Module, file: str, constants: dict[str, str], name_of: Callable[[ast.expr], str | None], table: RouteTable
) -> None:
    """Add the routers, the mounts and the routes of one file to `table`."""

    def text(node: ast.expr | None) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        return constants.get(node.id) if isinstance(node, ast.Name) else None

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and _called(node.value) in ROUTER_CLASSES:
            prefix = _keyword(node.value, "prefix", "url_prefix")
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                name = name_of(target)
                if name:
                    table.prefixes[name] = text(prefix) if prefix else ""
        elif isinstance(node, ast.Call) and _called(node) in MOUNTS and isinstance(node.func, ast.Attribute) and node.args:
            owner, router, prefix = name_of(node.func.value), name_of(node.args[0]), _keyword(node, "prefix", "url_prefix")
            if owner and router:
                replaces = node.func.attr == "register_blueprint" and prefix is not None
                table.mounts.setdefault(router, []).append(_Mount(owner, text(prefix) if prefix else "", replaces))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                    continue
                router = name_of(decorator.func.value)
                path = text(decorator.args[0] if decorator.args else _keyword(decorator, "path", "rule", "uri"))
                if router is not None and path is not None:
                    routes = table.routes.setdefault((file, node.lineno), [])
                    routes += [(router, verb, path) for verb in _verbs(decorator, decorator.func.attr)]


def _verbs(decorator: ast.Call, method: str) -> list[str]:
    if method in VERBS:
        return [method.upper()]
    if method not in ANY_VERB:
        return []
    methods = _keyword(decorator, "methods")
    if methods is None:
        return ["GET"]
    if not isinstance(methods, (ast.List, ast.Tuple, ast.Set)):
        return []
    return [m.value.upper() for m in methods.elts if isinstance(m, ast.Constant) and isinstance(m.value, str)]


def _called(node: ast.expr | None) -> str | None:
    """The last part of what is called: "APIRouter" for `fastapi.APIRouter(...)`."""
    if not isinstance(node, ast.Call):
        return None
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)


def _keyword(call: ast.expr | None, *names: str) -> ast.expr | None:
    keywords = call.keywords if isinstance(call, ast.Call) else []
    return next((k.value for k in keywords if k.arg in names), None)


def _join(prefix: str, path: str) -> str:
    if not prefix.strip("/"):
        return path or "/"
    if not path:
        return prefix
    return prefix.rstrip("/") + "/" + path.removeprefix("/")
