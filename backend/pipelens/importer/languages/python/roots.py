"""Where the project's Python files import from, and which project file an imported name means.

A repository may keep its package in a sub-folder: `backend/pkg/config.py` is imported as `pkg.config`, although
its facts are called `backend.pkg.config`. The folder `backend` is an *import root*. Roots are found by reading:

- the project's import root, and folders named in packaging files (see declared.py) -> "declared"
- the folder above a package (a folder with an __init__.py)
- a folder with a packaging file, a script (`if __name__ == "__main__":`) or a test file directly in it
- any other folder with Python files: only a possible root, for the files below it

Which root a name comes from, for one importing file. If a step does not settle it, the name means nothing:

1. A file inside a package means that package by its name.
2. A script finds what lies in its own folder, before the standard library and installed packages, as Python does.
3. The standard library and the packages the project depends on are never project files.
4. The nearest root above the file. If that is only a possible root, no other root above may have the name too.
5. Packages of other roots, and modules of declared roots, when exactly one fits.

Nothing is installed or run.
"""

from __future__ import annotations

import posixpath
import re
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pipelens.importer.languages.base import read_inside
from pipelens.importer.languages.python.declared import read_declared
from pipelens.importer.languages.python.detect import TABLE

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject

MAIN_GUARD = re.compile(rb"^if\s*\(?\s*(__name__\s*==|['\"]__main__['\"]\s*==)", re.MULTILINE)
TEST_FILE = re.compile(r"(test_.*|.*_test|conftest)\.py")
LIBRARIES = frozenset(name.split(".")[0] for name in TABLE.functions) | {"openai", "anthropic", "langchain"}


@dataclass(frozen=True)
class _Hit:
    """A dotted name found under one root."""

    path: str  # the module's path, as in ImportRoots.modules
    length: int  # how many parts of the name are the module
    whole: bool  # the first part is a module or a package with an __init__.py, not just a folder


class ImportRoots:
    """Looks up imported names the way Python would, from the roots this project has.

    Paths in here start at the folder the fact ids start at: the project folder, or its parent when the
    project folder is itself a package.
    """

    def __init__(self, project: FetchedProject, files: list[str]):
        self.prefix = f"{project.root.name}/" if project.import_root == project.root.parent else ""
        self.modules = {self.prefix + file: file for file in files}
        self.names = {file: module_name(project.module_path(file)) for file in files}
        self.packages = {posixpath.dirname(p) for p in self.modules if posixpath.basename(p) == "__init__.py"}
        self.folders = {folder for path in self.modules for folder in _above(path)}
        self.scripts = {path for path in self.modules if self._is_script(project, path)}
        self._by_name: dict[str, list[str]] = {}
        for file in files:
            self._by_name.setdefault(self.names[file], []).append(file)

        declared = read_declared(sorted(self.folders), lambda path: self._read(project, path))
        self.installed = (declared.installed | LIBRARIES) - declared.own
        self.declared = declared.roots | {"src" if project.import_root == project.root / "src" else ""}
        self.package_roots = {self._package_root(folder) for folder in self.packages}
        runs = {posixpath.dirname(p) for p in self.modules if TEST_FILE.fullmatch(posixpath.basename(p))}
        runs |= {posixpath.dirname(p) for p in self.scripts}
        self.sure = (self.declared | self.package_roots | declared.homes | runs) - self.packages
        self.possible = {posixpath.dirname(p) for p in self.modules} - self.packages

    def qualify(self, dotted: str, file: str) -> str | None:
        """The name in fact ids of what `file` imports as `dotted`, or None if that is not clearly a project file."""
        parts = dotted.split(".")
        hit = self._choose(parts, self.prefix + file)
        if hit is None:
            return None
        name = self.names[self.modules[hit.path]]
        if len(self._by_name[name]) > 1:  # two files with one name: the ids cannot tell them apart
            return None
        return ".".join([name, *parts[hit.length :]])

    def find_file(self, dotted: str, file: str) -> str | None:
        """The project file of the module that `file` imports as `dotted` (or imports the name from)."""
        hit = self._choose(dotted.split("."), self.prefix + file)
        return self.modules[hit.path] if hit else None

    def is_project_name(self, dotted: str) -> bool:
        """Does a project module's name in fact ids start this dotted name?"""
        parts = dotted.split(".")
        return any(".".join(parts[:n]) in self._by_name for n in range(1, len(parts) + 1))

    # ---- choosing a root

    def _choose(self, parts: list[str], path: str) -> _Hit | None:
        head, here = parts[0], posixpath.dirname(path)
        if here in self.packages:
            root = self._package_root(here)
            if head == path.removeprefix(f"{root}/" if root else "").split("/")[0]:
                return self._at(root, parts)
        if head in sys.builtin_module_names:
            return None
        if path in self.scripts and here not in self.packages:
            hit = self._at(here, parts)
            if hit and hit.whole:
                return hit
        if head in sys.stdlib_module_names or head in self.installed:
            return None
        above = [(root, hit) for root in _above(path) if self._may_start(root, head, path) and (hit := self._at(root, parts))]
        if above:
            root, hit = above[0]
            return hit if len(above) == 1 or root in self.sure or _holds(root, head, path) else None
        return self._elsewhere(parts)

    def _may_start(self, root: str, head: str, path: str) -> bool:
        """Can a file at `path` import `head` from this folder above it?"""
        if root in self.packages:
            return root == posixpath.dirname(path) and path in self.scripts  # `python pkg/tool.py`
        return root in self.sure or root in self.possible or _holds(root, head, path)

    def _elsewhere(self, parts: list[str]) -> _Hit | None:
        """The one module that fits under a root that is not above the file."""
        hits = {}
        for root in self.declared | self.package_roots:
            hit = self._at(root, parts)
            if hit and (root in self.declared or posixpath.join(root, parts[0]) in self.packages):
                hits[hit.path] = hit
        return next(iter(hits.values())) if len(hits) == 1 else None

    def _at(self, root: str, parts: list[str]) -> _Hit | None:
        """Walk down from a root as Python does: a package wins over a module, a module over a plain folder."""
        hit, folder = None, root
        for length, part in enumerate(parts, 1):
            folder = posixpath.join(folder, part)
            whole = hit.whole if hit else length == 1
            if folder in self.packages:
                hit = _Hit(f"{folder}/__init__.py", length, whole)
            elif f"{folder}.py" in self.modules:
                return _Hit(f"{folder}.py", length, whole)
            elif folder not in self.folders:
                break
        return hit

    # ---- reading the project

    def _package_root(self, folder: str) -> str:
        """The first folder above a chain of packages."""
        while folder in self.packages:
            folder = posixpath.dirname(folder)
        return folder

    def _is_script(self, project: FetchedProject, path: str) -> bool:
        if posixpath.basename(path) == "__main__.py":
            return True
        try:
            return MAIN_GUARD.search((project.root / self.modules[path]).read_bytes()) is not None
        except OSError:
            return False

    def _read(self, project: FetchedProject, path: str) -> str | None:
        """A packaging file inside the project (the parent of a chosen package folder is not)."""
        return read_inside(project.root, path.removeprefix(self.prefix)) if path.startswith(self.prefix) else None


def module_name(path: str) -> str:
    """'pkg/mod.py' -> 'pkg.mod'; 'pkg/__init__.py' -> 'pkg'."""
    parts = path.removesuffix(".py").split("/")
    if len(parts) > 1 and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _above(path: str) -> list[str]:
    """The folders a file is in, nearest first, down to "" (the top)."""
    folders = [posixpath.dirname(path)]
    while folders[-1]:
        folders.append(posixpath.dirname(folders[-1]))
    return folders


def _holds(root: str, head: str, path: str) -> bool:
    """Is the file itself inside `root/head`? Then `head` is how it names its own top folder."""
    return path.startswith(posixpath.join(root, head) + "/")
