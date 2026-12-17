"""Which project file each Rust file brings in with `mod x;` or `use crate::a::b`.

Only reads files. A path is followed on disk (`a/b.rs` or `a/b/mod.rs`) from the crate's source folder, so a name
that is not a module file (a function, a type, another crate) gives the file of the module it sits in, or nothing.
"""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from pipelens.importer.facts import FileImport
from pipelens.importer.languages.rust import syntax as rs
from pipelens.importer.languages.rust.manifests import Crate, RustManifests
from pipelens.importer.languages.rust.parse import _use_paths
from pipelens.importer.source import OutsideProject, resolve_inside

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject


def rust_file_imports(project: FetchedProject, manifests: RustManifests, files: list[str]) -> list[FileImport]:
    """The project files each given Rust file imports, in file and line order."""
    known = set(files)
    found: list[FileImport] = []
    for file in files:
        try:
            tree = rs.parse(resolve_inside(project.root, file).read_bytes())
        except (OSError, OutsideProject):
            continue
        crate = _crate_of(manifests, file)
        base = _source_folder(crate) if crate else posixpath.dirname(file)
        for node in rs.walk(tree.root_node):
            if node.type == "mod_item" and rs.field(node, "body") is None:
                target = _mod_file(file, rs.text(rs.field(node, "name")), base, known)
                paths = [(rs.text(rs.field(node, "name")), target)] if target else []
            elif node.type == "use_declaration":
                paths = [("::".join(path), _use_file(file, path, base, crate, known)) for path, _ in _use_paths(rs.field(node, "argument"), [])]
            else:
                continue
            for written, target in paths:
                if target and target != file:
                    found.append(FileImport(file=file, target=target, line=rs.line(node), text=written))
    unique = {(i.file, i.line, i.target): i for i in found}
    return [unique[key] for key in sorted(unique)]


def _crate_of(manifests: RustManifests, file: str) -> Crate | None:
    """The crate whose folder holds the file (the deepest one)."""
    inside = [c for c in manifests.crates if not c.dir or file.startswith(c.dir + "/")]
    return max(inside, key=lambda c: len(c.dir), default=None)


def _source_folder(crate: Crate) -> str:
    """The folder of the crate's root file (`src`)."""
    root = crate.lib or (crate.bins[0][1] if crate.bins else None)
    return posixpath.dirname(root) if root else posixpath.join(crate.dir, "src") if crate.dir else "src"


def _module_path(file: str, base: str) -> list[str]:
    """The module a file is, as names below the crate root: 'src/a/b.rs' -> ['a', 'b']."""
    rel = posixpath.relpath(file, base) if base else file
    parts = rel.removesuffix(".rs").split("/")
    if parts and parts[-1] in ("mod", "lib", "main") and len(parts) >= 1:
        parts = parts[:-1] if parts[-1] != "mod" or len(parts) > 1 else []
    return [p for p in parts if p and p != ".."]


def _mod_file(file: str, name: str, base: str, known: set[str]) -> str | None:
    """Where `mod name;` written in `file` looks: next to a root file or mod.rs, else in a folder named after the file."""
    folder = posixpath.dirname(file)
    stem = posixpath.basename(file).removesuffix(".rs")
    own = folder if stem in ("mod", "lib", "main") else posixpath.join(folder, stem)
    return _module_file(own, name, known)


def _module_file(folder: str, name: str, known: set[str]) -> str | None:
    for candidate in (posixpath.join(folder, f"{name}.rs"), posixpath.join(folder, name, "mod.rs")):
        if candidate in known:
            return candidate
    return None


def _use_file(file: str, path: list[str], base: str, crate: Crate | None, known: set[str]) -> str | None:
    """The file of the deepest module a `use` path names, or None."""
    if not path:
        return None
    head, rest = path[0], path[1:]
    if head == "crate":
        modules, folder = rest, base
    elif head == "self":
        modules, folder = _module_path(file, base) + rest, base
    elif head == "super":
        here, rest = _module_path(file, base)[:-1], rest
        while rest and rest[0] == "super":
            here, rest = here[:-1], rest[1:]
        modules, folder = here + rest, base
    elif crate is not None and crate.lib and head == crate.name:
        modules, folder = rest, posixpath.dirname(crate.lib)
    else:
        return None  # another crate, or a name written in this file
    for length in range(len(modules), 0, -1):
        found = _module_file(posixpath.join(folder, *modules[: length - 1]), modules[length - 1], known)
        if found:
            return found
    return None
