"""Which project file each Python file imports (`import a.b`, `from a import b`, `from . import c`).

Only reads files with `ast`. Which file a name means is decided in roots.py, the same way as for calls.
A module that is not a project file (a package, the standard library) gives nothing.
"""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from pipelens.importer.facts import FileImport
from pipelens.importer.languages.python.roots import ImportRoots, module_name
from pipelens.importer.source import OutsideProject, resolve_inside

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject


def python_file_imports(project: FetchedProject, roots: ImportRoots, files: list[str]) -> list[FileImport]:
    """The project files each given Python file imports, in file and line order."""
    names = {module_name(project.module_path(f)): f for f in files}
    found: list[FileImport] = []
    for file in files:
        try:
            tree = ast.parse(resolve_inside(project.root, file).read_bytes(), filename=file)
        except (OSError, OutsideProject, SyntaxError, ValueError):
            continue
        package = _package_of(module_name(project.module_path(file)), file)
        for node in ast.walk(tree):
            spec = _specs(node, package)
            if spec is None:
                continue
            written, candidates = spec
            relative = isinstance(node, ast.ImportFrom) and node.level > 0
            targets = {_find(names, c) if relative else roots.find_file(c, file) for c in candidates} - {None, file}
            found += [FileImport(file=file, target=t, line=node.lineno, text=written) for t in sorted(targets)]  # type: ignore[type-var]
    return sorted(found, key=lambda i: (i.file, i.line, i.target))


def _package_of(module: str, file: str) -> str:
    """The package a file's relative imports start from."""
    if file.endswith("__init__.py"):
        return module
    return module.rpartition(".")[0]


def _specs(node: ast.AST, package: str) -> tuple[str, list[str]] | None:
    """(the import as written, the dotted names it may mean) for an import statement."""
    if isinstance(node, ast.Import):
        return ", ".join(alias.name for alias in node.names), [alias.name for alias in node.names]
    if not isinstance(node, ast.ImportFrom):
        return None
    base = _absolute(node, package)
    if base is None:
        return None
    names = [f"{base}.{alias.name}" if base else alias.name for alias in node.names if alias.name != "*"]
    return "." * node.level + (node.module or ""), names or ([base] if base else [])


def _absolute(node: ast.ImportFrom, package: str) -> str | None:
    """The dotted module a `from` import names, with leading dots resolved against the package."""
    if node.level == 0:
        return node.module or ""
    parts = package.split(".") if package else []
    if node.level - 1 > len(parts):
        return None
    parts = parts[: len(parts) - (node.level - 1)]
    if node.module:
        parts.append(node.module)
    return ".".join(parts)


def _find(names: dict[str, str], dotted: str) -> str | None:
    """The file of the longest module name that is a prefix of `dotted` (a name inside a module means the module)."""
    parts = dotted.split(".")
    while parts:
        hit = names.get(".".join(parts))
        if hit is not None:
            return hit
        parts.pop()
    return None
