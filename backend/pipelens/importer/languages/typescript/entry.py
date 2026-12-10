"""Entry points of TypeScript / JavaScript code.

- package.json `bin`, `main` and `scripts` that run a file (`node x`, `tsx x`, `ts-node x`):
  the calls in that file's top-level code. Built paths (`dist/x.js`) are mapped back to the
  sources through tsconfig `outDir`/`rootDir`; if that fails there is a warning.
- Express / Fastify / Hono: `app.<method>(path, handler)`, `fastify.route({...})` (found in
  `parse.py`, resolved in `link.py`).
- NestJS: `@Get()/@Post()/...` methods of `@Controller()` classes.
- Next.js: exported GET/POST/... of `app/**/route.(ts|js)`, the default export of
  `pages/api/**`, and `'use server'` files and functions.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from pipelens.importer.languages.base import ParsedProject
from pipelens.importer.languages.typescript.manifests import TsManifests

if TYPE_CHECKING:
    from pipelens.importer.graph import FunctionIndex

HTTP_VERBS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
APP_ROUTE = re.compile(r"(?:^|/)app/(?:(.*)/)?route\.(?:ts|js|mjs|tsx|jsx)$")
PAGES_API = re.compile(r"(?:^|/)pages/(api(?:/.*)?)\.(?:ts|js|mjs|tsx|jsx)$")


def find_entry_points(manifests: TsManifests, parsed: ParsedProject, index: FunctionIndex) -> dict[str, list[str]]:
    roots: dict[str, list[str]] = {}
    known = set(index.functions.values())

    def add(function_id: str, reason: str) -> None:
        if function_id not in known:
            return
        if reason not in roots.setdefault(function_id, []):
            roots[function_id].append(reason)

    modules = {m.file: m for m in parsed.modules if m.id.startswith("mod:ts:")}
    for file, reasons in manifests.run_files.items():
        module = modules.get(file)
        if module is None:
            continue
        for site in module.entry_calls:
            for function_id, _ in index.resolve_site(site):
                for reason in reasons:
                    add(function_id, reason)
    for function_id, reasons in manifests.entries.items():
        for reason in reasons:
            add(function_id, reason)
    for file, info in sorted(manifests.infos.items()):
        route = APP_ROUTE.search(file)
        if route:
            path = "/" + "/".join(p for p in (route.group(1) or "").split("/") if p and not p.startswith("("))
            for verb in HTTP_VERBS:
                function_id = _exported_function(manifests, file, verb)
                if function_id:
                    add(function_id, f"web route {verb} {path}")
        pages = PAGES_API.search(file)
        if pages:
            path = "/" + pages.group(1).removesuffix("/index")
            function_id = _exported_function(manifests, file, "default")
            if function_id:
                add(function_id, f"web route {path}")
        if info.use_server:
            for name in sorted(info.exports):
                function_id = _exported_function(manifests, file, name)
                if function_id:
                    add(function_id, "server action ('use server')")
        for function_id in info.server_functions:
            add(function_id, "server action ('use server')")
    return roots


def _exported_function(manifests: TsManifests, file: str, name: str) -> str | None:
    """The id of a function this file exports under `name` (defined in the file itself)."""
    info = manifests.infos[file]
    export = info.exports.get(name)
    if export is None or export[0] != "local":
        return None
    return info.function_ids.get(export[1])  # type: ignore[arg-type]
