"""package.json and tsconfig.json / jsconfig.json, read only, never from outside the project.

Also module resolution: which project file an import like "./bot", "@lib/answer" or
"my-workspace-pkg" means. Anything that is not a project file is a package (external).
"""

from __future__ import annotations

import json
import os
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pipelens.importer.facts import ImportNote
from pipelens.importer.languages.base import MAX_MANIFEST_BYTES, Manifests, read_inside  # noqa: F401  (read_inside: old import path)

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject
    from pipelens.importer.languages.typescript.parse import FileInfo

SOURCE_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
TS_SUFFIXES = (".ts", ".tsx")
BUILT_SUFFIXES = (".js", ".jsx", ".mjs", ".cjs")
CONFIG_NAMES = ("tsconfig.json", "jsconfig.json")
MAX_EXTENDS = 5
RUNNERS = frozenset(
    {"node", "tsx", "ts-node", "ts-node-esm", "ts-node-dev", "nodemon", "bun", "vite-node", "esno", "esr", "babel-node"}
)
FLAGS_WITH_VALUE = frozenset({"-r", "--require", "--import", "--loader", "--experimental-loader", "-P", "--project"})

Resolved = tuple[Literal["file", "package", "missing"], str]


def load_jsonc(text: str) -> object:
    """JSON with // and /* */ comments and trailing commas (as tsconfig allows). Raises ValueError."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        char = text[i]
        if char == '"':
            end = i + 1
            while end < n and text[end] != '"':
                end += 2 if text[end] == "\\" else 1
            out.append(text[i : end + 1])
            i = end + 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            out.append(char)
            i += 1
    cleaned = re.sub(r",(\s*[}\]])", r"\1", "".join(out))
    return json.loads(cleaned)


def _norm(path: str) -> str:
    """A project-relative posix path, normalised; '' for the project folder itself."""
    normal = posixpath.normpath(path)
    return "" if normal == "." else normal


def _join(folder: str, path: str) -> str:
    return _norm(posixpath.join(folder, path)) if folder else _norm(path)


def _inside(path: str) -> bool:
    return not (path.startswith("/") or path == ".." or path.startswith("../"))


@dataclass
class TsConfig:
    """The parts of a tsconfig.json (after `extends`) that module resolution needs."""

    folder: str
    base_url: str | None = None
    paths: list[tuple[str, list[str]]] = field(default_factory=list)  # pattern -> project paths with "*"
    out_dir: str | None = None
    root_dir: str | None = None
    name: str = "tsconfig.json"  # the file this was read from


@dataclass
class Package:
    folder: str
    name: str
    data: dict


@dataclass
class TsManifests(Manifests):
    """What the TypeScript adapter read, plus what parsing collects for `link`."""

    files: frozenset[str] = frozenset()  # the project's TS/JS files
    configs: dict[str, TsConfig] = field(default_factory=dict)  # folder -> config
    build_configs: dict[str, list[TsConfig]] = field(default_factory=dict)  # folder -> every tsconfig*.json, tsconfig.json first
    packages: list[Package] = field(default_factory=list)
    run_files: dict[str, list[str]] = field(default_factory=dict)  # file -> reasons (package.json bin/main/scripts)
    notes: list[ImportNote] = field(default_factory=list)
    infos: dict[str, FileInfo] = field(default_factory=dict)  # filled by parse_file
    entries: dict[str, list[str]] = field(default_factory=dict)  # filled by link: function id -> reasons

    # ---- resolving imports

    def resolve(self, from_file: str, spec: str) -> Resolved:
        """("file", path) for a project file, ("package", spec) for anything else, ("missing", spec) if a
        relative or aliased import names no project file."""
        if spec.startswith(("./", "../")) or spec in (".", ".."):
            found = self._probe(_join(posixpath.dirname(from_file), spec))
            return ("file", found) if found else ("missing", spec)
        if spec.startswith("/") or not spec:
            return ("missing", spec)  # absolute paths are never followed
        config = self.config_for(from_file)
        if config is not None:
            matched = False
            for pattern, targets in config.paths:
                star = _match(pattern, spec)
                if star is None:
                    continue
                matched = True
                for target in targets:
                    found = self._probe(target.replace("*", star, 1))
                    if found:
                        return ("file", found)
            if config.base_url is not None:
                found = self._probe(_join(config.base_url, spec))
                if found:
                    return ("file", found)
            if matched and "*" not in [p for p, _ in config.paths]:
                return ("missing", spec)
        for package in self.packages:
            if package.folder and (spec == package.name or spec.startswith(package.name + "/")):
                found = self._package_file(package, spec[len(package.name) :].lstrip("/"))
                if found:
                    return ("file", found)
        return ("package", spec)

    def config_for(self, file: str) -> TsConfig | None:
        """The nearest tsconfig.json / jsconfig.json in the file's folder or above."""
        folder = posixpath.dirname(file)
        while True:
            if folder in self.configs:
                return self.configs[folder]
            if not folder:
                return None
            folder = posixpath.dirname(folder)

    def _probe(self, path: str) -> str | None:
        """The project file an import path means: as written, with an extension, or its index file."""
        path = _norm(path)
        if not _inside(path):
            return None
        stem, suffix = posixpath.splitext(path)
        candidates = [path] if suffix in SOURCE_SUFFIXES else []
        if suffix in BUILT_SUFFIXES:  # TypeScript convention: "./x.js" means ./x.ts
            candidates = [stem + ".ts", stem + ".tsx", *candidates]
        candidates += [path + s for s in SOURCE_SUFFIXES]
        candidates += [_join(path, "index" + s) for s in SOURCE_SUFFIXES]
        return next((c for c in candidates if c in self.files), None)

    def _package_file(self, package: Package, sub: str) -> str | None:
        if sub:
            return self._probe(_join(package.folder, sub)) or self._probe(_join(package.folder, "src/" + sub))
        for key in ("source", "main", "module"):
            value = package.data.get(key)
            if isinstance(value, str):
                found = self.source_of(_join(package.folder, value))
                if found:
                    return found
        return self._probe(_join(package.folder, "src/index")) or self._probe(_join(package.folder, "index"))

    def source_of(self, path: str) -> str | None:
        """A file that package.json runs, mapped back from a built file (outDir -> rootDir) if needed."""
        found = self._probe(path)
        if found:
            return found
        for config in self._configs_with_out_dir_of(path):
            prefix = config.out_dir + "/"  # type: ignore[operator]
            root_dir = config.root_dir if config.root_dir is not None else self._common_folder(config)
            stem = posixpath.splitext(_join(root_dir, path[len(prefix) :]))[0]
            found = self._probe(stem)
            if found:
                return found
        return None

    def _configs_with_out_dir_of(self, path: str) -> list[TsConfig]:
        """The tsconfig*.json files whose outDir holds `path`, nearest folder first.

        In one folder tsconfig.json wins a tie, then the file name order (tsconfig.build.json, ...)."""
        found: list[TsConfig] = []
        folder = posixpath.dirname(path)
        while True:
            for config in self.build_configs.get(folder, []):
                if config.out_dir and path.startswith(config.out_dir + "/"):
                    found.append(config)
            if not folder:
                return found
            folder = posixpath.dirname(folder)

    def _common_folder(self, config: TsConfig) -> str:
        """TypeScript's default rootDir: the common folder of the config's .ts files."""
        mine = [
            f
            for f in sorted(self.files)
            if f.endswith(TS_SUFFIXES)
            and (not config.folder or f.startswith(config.folder + "/"))
            and not (config.out_dir and f.startswith(config.out_dir + "/"))
        ]
        if not mine:
            return config.folder
        return posixpath.commonpath([posixpath.dirname(f) or "." for f in mine]).removeprefix(".")


def _match(pattern: str, spec: str) -> str | None:
    """What "*" stands for when `spec` matches a tsconfig paths pattern; "" for an exact match."""
    if "*" not in pattern:
        return "" if pattern == spec else None
    head, tail = pattern.split("*", 1)
    if spec.startswith(head) and spec.endswith(tail) and len(spec) >= len(head) + len(tail):
        return spec[len(head) : len(spec) - len(tail)]
    return None


# --------------------------------------------------------------------------- reading


def read_manifests(project: FetchedProject) -> TsManifests:
    files = frozenset(f for f in project.files if f.endswith(SOURCE_SUFFIXES))
    manifests = TsManifests(files=files)
    folders = _folders_of(sorted(files))
    for folder in folders:
        config = _read_config(project.root, folder, manifests.notes)
        if config is not None:
            manifests.configs[folder] = config
        built = _read_build_configs(project.root, folder, manifests.notes)
        if built:
            manifests.build_configs[folder] = built
        package = _read_package(project.root, folder)
        if package is not None:
            manifests.packages.append(package)
    root_package = next((p for p in manifests.packages if not p.folder), None)
    if root_package is not None:
        scripts = root_package.data.get("scripts")
        if isinstance(scripts, dict):
            manifests.scripts = {k: v for k, v in sorted(scripts.items()) if isinstance(v, str)}
    _find_run_files(manifests)
    return manifests


def _folders_of(files: list[str]) -> list[str]:
    """Every folder that holds a source file, and the folders above it, sorted ('' is the project)."""
    folders = {""}
    for file in files:
        folder = posixpath.dirname(file)
        while folder and folder not in folders:
            folders.add(folder)
            folder = posixpath.dirname(folder)
    return sorted(folders)


def _read_json(root: Path, rel: str) -> dict | None:
    text = read_inside(root, rel)
    if text is None:
        return None
    try:
        data = load_jsonc(text)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _read_package(root: Path, folder: str) -> Package | None:
    data = _read_json(root, _join(folder, "package.json"))
    if data is None:
        return None
    name = data.get("name")
    return Package(folder=folder, name=name if isinstance(name, str) else "", data=data)


def _read_config(root: Path, folder: str, notes: list[ImportNote]) -> TsConfig | None:
    name = next((n for n in CONFIG_NAMES if read_inside(root, _join(folder, n)) is not None), None)
    if name is None:
        return None
    config = TsConfig(folder=folder, name=name)
    _apply_config(root, _join(folder, name), config, notes, seen=set())
    return config


def _read_build_configs(root: Path, folder: str, notes: list[ImportNote]) -> list[TsConfig]:
    """Every tsconfig*.json of the folder (tsconfig.json first, then by name): they say where built files come from."""
    configs: list[TsConfig] = []
    for name in _config_file_names(root, folder):
        config = TsConfig(folder=folder, name=name)
        _apply_config(root, _join(folder, name), config, [], seen=set())  # warnings come from the main config only
        configs.append(config)
    return configs


def _config_file_names(root: Path, folder: str) -> list[str]:
    """The names of the tsconfig*.json files in a project folder (not through a symlink)."""
    try:
        base = root.resolve()
        joined = Path(os.path.normpath(base / folder))
        if not joined.resolve().is_relative_to(base) or joined.resolve() != joined:
            return []
        names = [e.name for e in os.scandir(joined) if e.is_file(follow_symlinks=False)]
    except (OSError, ValueError, RuntimeError):
        return []
    found = [n for n in names if n.startswith("tsconfig") and n.endswith(".json")]
    return sorted(found, key=lambda n: (n != "tsconfig.json", n))


def _apply_config(root: Path, rel: str, config: TsConfig, notes: list[ImportNote], seen: set[str]) -> None:
    """Read one config file: its `extends` first (only inside the project), then its own options."""
    if rel in seen or len(seen) > MAX_EXTENDS:
        return
    seen.add(rel)
    data = _read_json(root, rel)
    if data is None:
        return
    here = posixpath.dirname(rel)
    extends = data.get("extends")
    for parent in [extends] if isinstance(extends, str) else extends if isinstance(extends, list) else []:
        if not isinstance(parent, str) or not parent.startswith((".", "/")):
            continue  # a package name: lives in node_modules, which is never read
        target = parent if parent.endswith(".json") else parent + ".json"
        joined = _join(here, target) if not parent.startswith("/") else parent
        if not _inside(joined) or read_inside(root, joined) is None:
            message = f"tsconfig 'extends' points outside the project or to a missing file ({parent}); not read."
            notes.append(ImportNote(code="file_skipped", file=rel, message=message))
            continue
        _apply_config(root, joined, config, notes, seen)
    options = data.get("compilerOptions")
    if not isinstance(options, dict):
        return
    base_url = options.get("baseUrl")
    if isinstance(base_url, str) and _inside(_join(here, base_url)):
        config.base_url = _join(here, base_url)
    paths = options.get("paths")
    if isinstance(paths, dict):
        base = config.base_url if isinstance(base_url, str) and config.base_url is not None else here
        config.paths = [
            (pattern, [_join(base, t) for t in targets if isinstance(t, str) and _inside(_join(base, t))])
            for pattern, targets in paths.items()
            if isinstance(pattern, str) and isinstance(targets, list)
        ]
    for key, attr in (("outDir", "out_dir"), ("rootDir", "root_dir")):
        value = options.get(key)
        if isinstance(value, str) and _inside(_join(here, value)):
            setattr(config, attr, _join(here, value))


def _find_run_files(manifests: TsManifests) -> None:
    """Files that package.json starts: `bin`, `main`, and `scripts` that run a file."""
    for package in manifests.packages:
        targets: list[tuple[str, str]] = []
        bin_field = package.data.get("bin")
        if isinstance(bin_field, str):
            targets.append(("package.json bin", bin_field))
        elif isinstance(bin_field, dict):
            targets += [(f"package.json bin '{k}'", v) for k, v in sorted(bin_field.items()) if isinstance(v, str)]
        main = package.data.get("main")
        if isinstance(main, str):
            targets.append(("package.json main", main))
        scripts = package.data.get("scripts")
        if isinstance(scripts, dict):
            for name, command in sorted(scripts.items()):
                if isinstance(command, str):
                    targets += [(f"package.json script '{name}'", t) for t in script_targets(command)]
        where = _join(package.folder, "package.json")
        for reason, target in targets:
            path = _join(package.folder, target)
            found = manifests.source_of(path) if _inside(path) else None
            if found is None:
                message = f"{reason} runs {target}, which is not a source file of the project; not used as an entry point."
                manifests.notes.append(ImportNote(code="file_skipped", file=where, message=message))
                continue
            reasons = manifests.run_files.setdefault(found, [])
            if reason not in reasons:
                reasons.append(reason)
    manifests.run_files = dict(sorted(manifests.run_files.items()))


def script_targets(command: str) -> list[str]:
    """The files a package.json script runs with node, tsx, ts-node, ... (nothing is run here)."""
    found: list[str] = []
    for part in re.split(r"&&|\|\||;|\|", command):
        words = part.split()
        for index, word in enumerate(words):
            if posixpath.basename(word) not in RUNNERS:
                continue
            rest = words[index + 1 :]
            skip_next = False
            for candidate in rest:
                if skip_next:
                    skip_next = False
                    continue
                if candidate in FLAGS_WITH_VALUE:
                    skip_next = True
                    continue
                if candidate.startswith("-") or candidate in ("watch", "run"):
                    continue
                if posixpath.splitext(candidate)[1] in SOURCE_SUFFIXES or "/" in candidate:
                    found.append(candidate.strip("'\""))
                break
            break
    return found
