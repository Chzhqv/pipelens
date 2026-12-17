"""The Python adapter: `ast` parsing, pyproject.toml scripts, Python frameworks."""

from __future__ import annotations

import tokenize
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from pipelens.importer.facts import FileImport, FunctionFact
from pipelens.importer.languages.base import BaseAdapter, Manifests, ParsedProject
from pipelens.importer.languages.python import entry
from pipelens.importer.languages.python.detect import TABLE
from pipelens.importer.languages.python.imports import python_file_imports
from pipelens.importer.languages.python.parse import parse_python_file, read_scripts
from pipelens.importer.languages.python.roots import ImportRoots
from pipelens.importer.languages.python.routes import RouteTable

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject
    from pipelens.importer.graph import FunctionIndex

EXTENSIONS = frozenset({".py"})


@dataclass
class PythonManifests(Manifests):
    roots: ImportRoots = field(kw_only=True)  # where the project's files import from
    routes: RouteTable = field(default_factory=RouteTable)  # filled while the files are parsed


class PythonAdapter(BaseAdapter):
    name = "python"
    id_tag = ""  # Python ids have no tag: "fn:support_bot.classify.classify_ticket"
    extensions = EXTENSIONS
    skip_dirs = frozenset({".venv", "venv", "__pycache__", ".tox", "site-packages"})
    test_dirs = frozenset({"tests"})
    llm_http = TABLE

    def read_manifests(self, project: FetchedProject) -> Manifests:
        files = [f for f in project.files if is_python(f)]
        return PythonManifests(scripts=read_scripts(project), roots=ImportRoots(project, files))

    def parse_file(self, project: FetchedProject, manifests: PythonManifests, file: str, out: ParsedProject) -> None:
        parse_python_file(project, manifests.roots, manifests.routes, file, out)

    def entry_points(self, manifests: PythonManifests, out: ParsedProject, index: FunctionIndex) -> dict[str, list[str]]:
        return entry.find_entry_points(manifests, manifests.routes, out, index, is_python)

    def is_public(self, function: FunctionFact) -> bool:
        return entry.is_public(function)

    def file_imports(self, project: FetchedProject, manifests: PythonManifests, out: ParsedProject) -> list[FileImport]:
        return python_file_imports(project, manifests.roots, [f for f in project.files if is_python(f)])

    def read_text(self, path: Path) -> str:
        """Numbered the same way `ast` numbers lines; respects a '# coding:' line."""
        try:
            with tokenize.open(path) as handle:
                return handle.read()
        except (SyntaxError, UnicodeDecodeError, LookupError):
            return path.read_text(encoding="utf-8", errors="replace")


def is_python(file: str) -> bool:
    return Path(file).suffix in EXTENSIONS


# --------------------------------------------------------------------------- import root


def find_import_root(root: Path, files: list[str], may_be_package: bool) -> Path:
    """Usually the project folder itself. Two exceptions:

    - the chosen folder is a package (has `__init__.py`): its parent. Not for git
      clones, whose folder name says nothing about the package name.
    - a `src/` layout: the `src` folder.

    Only Python files count: the import root is where Python code nodes import from.
    """
    files = [f for f in files if is_python(f)]
    if may_be_package and "__init__.py" in files and root.name.isidentifier():
        return root.parent
    if any(f.startswith("src/") for f in files) and "src/__init__.py" not in files:
        return root / "src"
    return root


def module_path(root: Path, import_root: Path, file: str) -> str:
    """The path of `file` as seen from the import root."""
    if import_root == root.parent:
        return f"{root.name}/{file}"
    if import_root == root / "src":
        return file.removeprefix("src/")
    return file
