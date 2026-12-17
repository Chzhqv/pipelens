"""What a project's Python packaging files say: the folders it imports from, and the packages it installs.

Reads pyproject.toml, setup.cfg, setup.py (only plain values, with `ast`), pytest.ini, tox.ini, Pipfile and
requirements files as text. A file or a value in a shape we do not know says nothing.
"""

from __future__ import annotations

import ast
import configparser
import posixpath
import re
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

PACKAGING_FILES = ("pyproject.toml", "setup.cfg", "setup.py")
REQUIREMENT_FILES = ("requirements.txt", "requirements-dev.txt", "requirements_dev.txt", "dev-requirements.txt")

# Packages that are imported by another name than they are installed by.
IMPORT_NAMES = {
    "attrs": "attr",
    "beautifulsoup4": "bs4",
    "gitpython": "git",
    "opencv_python": "cv2",
    "pillow": "PIL",
    "protobuf": "google",
    "pyjwt": "jwt",
    "python_dateutil": "dateutil",
    "python_dotenv": "dotenv",
    "python_telegram_bot": "telegram",
    "pyyaml": "yaml",
    "scikit_learn": "sklearn",
}


@dataclass
class Declared:
    """What the packaging files of one or more folders say."""

    roots: set[str] = field(default_factory=set)  # folders put on the import path by name
    homes: set[str] = field(default_factory=set)  # folders that hold a packaging file
    installed: set[str] = field(default_factory=set)  # import names of the packages it depends on
    own: set[str] = field(default_factory=set)  # import names of the packages the project itself makes


def read_declared(folders: Iterable[str], read: Callable[[str], str | None]) -> Declared:
    """Everything declared in the given folders. `read` gives a file's text, or None."""
    found = Declared()
    for folder in folders:
        texts = {name: read(posixpath.join(folder, name)) for name in PACKAGING_FILES}
        if any(text is not None for text in texts.values()):
            found.homes.add(folder)
        _read_pyproject(_toml(texts["pyproject.toml"]), folder, found)
        _read_setup_cfg(_ini(texts["setup.cfg"]), folder, found)
        _read_setup_py(texts["setup.py"], folder, found)
        for name in ("pytest.ini", "tox.ini"):
            _add_roots(found, folder, _words(_ini(read(posixpath.join(folder, name))).get("pytest", {}).get("pythonpath")))
        pipfile = _toml(read(posixpath.join(folder, "Pipfile")))
        for table in ("packages", "dev-packages"):
            _add_table(found, _dict(pipfile, table))
        for name in REQUIREMENT_FILES:
            _add_installed(found, (read(posixpath.join(folder, name)) or "").splitlines())
    return found


def import_names(requirement: str) -> set[str]:
    """'PyYAML>=6; python_version > "3"' -> {'pyyaml', 'yaml'}. Options, paths and comments give nothing."""
    match = re.match(r"\s*([A-Za-z0-9][\w.-]*)", requirement)
    if match is None or re.match(r"\s*[\w.+-]*[/:]", requirement):  # ./lib, git+https://..., https://...
        return set()
    name = re.sub(r"[-_.]+", "_", match[1]).lower()
    names = {name, IMPORT_NAMES.get(name, name)}
    return names | {"google"} if name.startswith("google_") else names


def _read_pyproject(data: dict, folder: str, found: Declared) -> None:
    project, tool = _dict(data, "project"), _dict(data, "tool")
    setuptools, poetry = _dict(tool, "setuptools"), _dict(tool, "poetry")
    _add_package_dir(found, folder, _dict(setuptools, "package-dir"))
    _add_roots(found, folder, _words(_dict(setuptools, "packages", "find").get("where")))
    _add_roots(found, folder, _words(_dict(tool, "pytest", "ini_options").get("pythonpath")))
    wheel = _dict(tool, "hatch", "build", "targets", "wheel")
    _add_roots(found, folder, [posixpath.dirname(p.rstrip("/")) for p in _words(wheel.get("packages"))])
    packages = poetry.get("packages")
    for package in packages if isinstance(packages, list) else []:
        if isinstance(package, dict):
            _add_roots(found, folder, _words(package.get("from")))

    for name in (project.get("name"), poetry.get("name")):
        found.own |= import_names(name) if isinstance(name, str) else set()
    for name, source in _dict(tool, "uv", "sources").items():
        if isinstance(source, dict) and ("workspace" in source or "path" in source):
            found.own |= import_names(name)
    _add_installed(found, _lines(project.get("dependencies")))
    for group in (*_dict(project, "optional-dependencies").values(), *_dict(data, "dependency-groups").values()):
        _add_installed(found, _lines(group))
    _add_table(found, _dict(poetry, "dependencies"))
    _add_table(found, _dict(poetry, "dev-dependencies"))
    for name in _dict(poetry, "group"):
        _add_table(found, _dict(poetry, "group", name, "dependencies"))


def _read_setup_cfg(data: dict[str, dict[str, str]], folder: str, found: Declared) -> None:
    options = data.get("options", {})
    pairs = [line.partition("=") for line in _lines(options.get("package_dir"))]
    _add_package_dir(found, folder, {name.strip(): path.strip() for name, _, path in pairs})
    _add_roots(found, folder, _words(data.get("options.packages.find", {}).get("where")))
    _add_roots(found, folder, _words(data.get("tool:pytest", {}).get("pythonpath")))
    found.own |= import_names(data.get("metadata", {}).get("name", ""))
    _add_installed(found, _lines(options.get("install_requires")))
    for extra in data.get("options.extras_require", {}).values():
        _add_installed(found, _lines(extra))


def _read_setup_py(text: str | None, folder: str, found: Declared) -> None:
    """The plain values of `setup(name=..., package_dir=..., install_requires=...)`. The file is never run."""
    try:
        tree = ast.parse(text or "")
    except (SyntaxError, ValueError, RecursionError):
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or ast.unparse(node.func) not in ("setup", "setuptools.setup"):
            continue
        values = {k.arg: _plain(k.value) for k in node.keywords if k.arg}
        if isinstance(values.get("name"), str):
            found.own |= import_names(values["name"])
        if isinstance(values.get("package_dir"), dict):
            _add_package_dir(found, folder, values["package_dir"])
        _add_installed(found, _lines(values.get("install_requires")))


def _add_package_dir(found: Declared, folder: str, mapping: dict) -> None:
    """`{"": "src"}` makes src a root; `{"pkg": "lib/pkg"}` makes lib one. A package under another name is left out."""
    for name, path in mapping.items():
        if not isinstance(name, str) or not isinstance(path, str):
            continue
        if not name:
            _add_roots(found, folder, [path])
        elif posixpath.basename(path.rstrip("/")) == name:
            _add_roots(found, folder, [posixpath.dirname(path.rstrip("/"))])


def _add_roots(found: Declared, folder: str, paths: Iterable[str]) -> None:
    """Paths are relative to the folder of the file that names them. One that leaves the project is left out."""
    for path in paths:
        joined = posixpath.normpath(posixpath.join(folder, path))
        if not joined.startswith(("/", "..")):
            found.roots.add("" if joined == "." else joined)


def _add_installed(found: Declared, requirements: Iterable[str]) -> None:
    for requirement in requirements:
        found.installed |= import_names(requirement)


def _add_table(found: Declared, table: dict) -> None:
    """Poetry and Pipfile dependencies: {name: version}. One with a path is a part of the project."""
    for name, value in table.items():
        local = isinstance(value, dict) and "path" in value
        (found.own if local else found.installed).update(import_names(name))


# --------------------------------------------------------------------------- reading values


def _toml(text: str | None) -> dict:
    try:
        return tomllib.loads(text or "")
    except (tomllib.TOMLDecodeError, RecursionError):
        return {}


def _ini(text: str | None) -> dict[str, dict[str, str]]:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(text or "")
    except configparser.Error:
        return {}
    return {section: dict(parser.items(section)) for section in parser.sections()}


def _dict(data: dict, *keys: str) -> dict:
    """The table at `keys`, or an empty one."""
    for key in keys:
        value = data.get(key)
        if not isinstance(value, dict):
            return {}
        data = value
    return data


def _lines(value: object) -> list[str]:
    """A list of texts, or a text with one entry per line."""
    if isinstance(value, str):
        return [line for line in value.splitlines() if line.strip()]
    return [item for item in value if isinstance(item, str)] if isinstance(value, (list, tuple)) else []


def _words(value: object) -> list[str]:
    """A list of paths, or a text with paths between spaces."""
    return value.split() if isinstance(value, str) else _lines(value)


def _plain(node: ast.expr) -> object:
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
