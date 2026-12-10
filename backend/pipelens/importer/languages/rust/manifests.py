"""Cargo.toml files, read only and never from outside the project: which crates there are.

A crate is one package (one Cargo.toml with [package]). Its roots: the library (src/lib.rs or
[lib] path) and the binaries (src/main.rs, src/bin/*.rs, src/bin/*/main.rs, [[bin]] paths).
A workspace lists its members in [workspace] members (simple "*" globs). Cargo is never run.
"""

from __future__ import annotations

import posixpath
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from pipelens.importer.facts import ImportNote
from pipelens.importer.languages.base import Manifests, read_inside

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject
    from pipelens.importer.languages.rust.parse import FileInfo

MAX_MEMBERS = 200


@dataclass
class Crate:
    """One Cargo package. `dir` is project-relative ("" for the project folder)."""

    package: str  # as written in Cargo.toml, e.g. "support-bot-rs"
    dir: str
    lib: str | None = None  # project-relative file
    bins: list[tuple[str, str, bool]] = field(default_factory=list)  # (name, file, declared in [[bin]])
    deps: list[str] = field(default_factory=list)  # extern names, "-" -> "_"

    @property
    def name(self) -> str:
        return self.package.replace("-", "_")


@dataclass
class RustManifests(Manifests):
    """The crates, plus what parsing collects for `link` and what `link` finds for entry points."""

    crates: list[Crate] = field(default_factory=list)
    notes: list[ImportNote] = field(default_factory=list)
    files: dict[str, FileInfo] = field(default_factory=dict)
    roots: dict[str, list[str]] = field(default_factory=dict)


def _norm(path: str) -> str:
    normal = posixpath.normpath(path)
    return "" if normal == "." else normal


def _join(folder: str, path: str) -> str:
    return _norm(posixpath.join(folder, path)) if folder else _norm(path)


def _inside(path: str) -> bool:
    return not (path.startswith("/") or path == ".." or path.startswith("../"))


def _load(root: Path, rel: str) -> dict | None:
    text = read_inside(root, rel)
    if text is None:
        return None
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def read_cargo(project: FetchedProject) -> RustManifests:
    """Every crate of the project. Problems become notes (warnings), never errors."""
    out = RustManifests()
    files = set(project.files)
    folders: list[str] = []
    root_data = _load(project.root, "Cargo.toml")
    if root_data is not None:
        folders.append("")
        workspace = root_data.get("workspace")
        if isinstance(workspace, dict):
            folders += _members(project.root, workspace.get("members"), out.notes)
    # A Cargo.toml next to the Rust files counts too (crates that are not workspace members).
    for file in sorted(f for f in files if f.endswith(".rs")):
        folder = posixpath.dirname(file)
        while True:
            if folder in folders:
                break
            if read_inside(project.root, _join(folder, "Cargo.toml")) is not None:
                folders.append(folder)
                break
            if not folder:
                break
            folder = posixpath.dirname(folder)
    seen: set[str] = set()
    for folder in folders:
        if folder in seen:
            continue
        seen.add(folder)
        data = root_data if folder == "" else _load(project.root, _join(folder, "Cargo.toml"))
        if data is None or not isinstance(data.get("package"), dict):
            continue
        out.crates.append(_crate(folder, data, files, out.notes))
    if not out.crates:
        out.crates.append(_crate_without_manifest(files))
    return out


def _members(root: Path, members: object, notes: list[ImportNote]) -> list[str]:
    """Workspace member folders that are inside the project. "*" works in the last part only."""
    if not isinstance(members, list):
        return []
    found: list[str] = []
    for member in members[:MAX_MEMBERS]:
        if not isinstance(member, str):
            continue
        path = _norm(member.rstrip("/"))
        if not _inside(path):
            notes.append(
                ImportNote(
                    code="file_skipped",
                    file="Cargo.toml",
                    message=f"Skipped workspace member '{member}': it is outside the project.",
                )
            )
            continue
        if path.endswith("/*") or path == "*":
            parent = path[:-2] if path != "*" else ""
            found += _subfolders(root, parent)
        elif "*" not in path and "?" not in path and "[" not in path:
            found.append(path)
    return found


def _subfolders(root: Path, parent: str) -> list[str]:
    """Real (not symlinked) folders inside `parent` that hold a Cargo.toml."""
    base = root.resolve()
    folder = base / parent if parent else base
    try:
        if folder.is_symlink() or not folder.resolve().is_relative_to(base) or not folder.is_dir():
            return []
        names = sorted(entry.name for entry in folder.iterdir() if entry.is_dir() and not entry.is_symlink())
    except OSError:
        return []
    return [_join(parent, name) for name in names if read_inside(root, _join(parent, f"{name}/Cargo.toml")) is not None]


def _crate(folder: str, data: dict, files: set[str], notes: list[ImportNote]) -> Crate:
    package = data["package"].get("name")
    crate = Crate(package=package if isinstance(package, str) and package else (posixpath.basename(folder) or "crate"), dir=folder)
    crate.deps = _deps(data)
    manifest = _join(folder, "Cargo.toml")

    def source(rel: str | None, what: str) -> str | None:
        if not isinstance(rel, str):
            return None
        if rel.startswith("/") or not _inside(_join(folder, rel)):
            notes.append(
                ImportNote(code="file_skipped", file=manifest, message=f"Skipped {what} '{rel}': it is outside the project.")
            )
            return None
        path = _join(folder, rel)
        return path if path in files else None

    lib = data.get("lib")
    crate.lib = source(lib.get("path"), "[lib] path") if isinstance(lib, dict) and "path" in lib else None
    if crate.lib is None and _join(folder, "src/lib.rs") in files:
        crate.lib = _join(folder, "src/lib.rs")

    declared: dict[str, str] = {}
    bins = data.get("bin")
    for entry in bins if isinstance(bins, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            continue
        name = entry["name"]
        if "path" in entry:
            path = source(entry["path"], "[[bin]] path")
        elif name == crate.package and _join(folder, "src/main.rs") in files:
            path = _join(folder, "src/main.rs")
        else:
            path = source(f"src/bin/{name}.rs", "[[bin]] path") or source(f"src/bin/{name}/main.rs", "[[bin]] path")
        if path:
            declared[path] = name
            crate.bins.append((name, path, True))
    auto: list[tuple[str, str]] = []
    if _join(folder, "src/main.rs") in files:
        auto.append((crate.package, _join(folder, "src/main.rs")))
    prefix = _join(folder, "src/bin") + "/"
    for file in sorted(files):
        if not file.startswith(prefix):
            continue
        rest = file[len(prefix) :]
        if "/" not in rest and rest.endswith(".rs"):
            auto.append((rest[:-3], file))
        elif rest.count("/") == 1 and rest.endswith("/main.rs"):
            auto.append((rest.split("/")[0], file))
    for name, path in auto:
        if path not in declared:
            crate.bins.append((name, path, False))
    return crate


def _deps(data: dict) -> list[str]:
    names: set[str] = set()
    tables = [data.get("dependencies")]
    target = data.get("target")
    if isinstance(target, dict):
        tables += [t.get("dependencies") for t in target.values() if isinstance(t, dict)]
    for table in tables:
        if isinstance(table, dict):
            names.update(str(key).replace("-", "_") for key in table)
    return sorted(names)


def _crate_without_manifest(files: set[str]) -> Crate:
    """No Cargo.toml at all: the usual root files, if they exist."""
    crate = Crate(package="crate", dir="")
    crate.lib = next((f for f in ("src/lib.rs", "lib.rs") if f in files), None)
    for path in ("src/main.rs", "main.rs"):
        if path in files:
            crate.bins.append(("main", path, False))
            break
    return crate
