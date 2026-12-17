"""Which project file each Python file imports (`import a.b`, `from a import b`, `from . import c`).

Only reads files with `ast`. A module that is not a project file (a package, the standard library) gives nothing.
"""

from __future__ import annotations

import ast
import posixpath
from typing import TYPE_CHECKING

from pipelens.importer.facts import FileImport
from pipelens.importer.languages.python.parse import module_name
from pipelens.importer.source import OutsideProject, resolve_inside

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject


def python_file_imports(project: FetchedProject, files: list[str]) -> list[FileImport]:
    """The project files each given Python file imports, in file and line order."""
    names = _module_names(project, files)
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
            targets = {_find(names, c) for c in candidates} - {None, file}
            found += [FileImport(file=file, target=t, line=node.lineno, text=written) for t in sorted(targets)]  # type: ignore[type-var]
    return sorted(found, key=lambda i: (i.file, i.line, i.target))


def _module_names(project: FetchedProject, files: list[str]) -> dict[str, str]:
    """Dotted module name -> file. Two names per file when they differ: how the project's import root sees it, and
    how Python sees it from the first folder above its chain of packages (folders with an __init__.py)."""
    names = {module_name(project.module_path(f)): f for f in files}
    packages = {posixpath.dirname(f) for f in files if posixpath.basename(f) == "__init__.py"}
    for file in files:
        folder, parts = posixpath.dirname(file), []
        while folder and folder in packages:
            parts.insert(0, posixpath.basename(folder))
            folder = posixpath.dirname(folder)
        if parts:
            names.setdefault(module_name("/".join([*parts, posixpath.basename(file)])), file)
    return names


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
