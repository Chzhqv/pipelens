"""Step 1: get the project's Python files.

A folder is read in place. A git URL is cloned (depth 1) into
`<imports_dir>/<import_id>/`. Nothing from the project is ever imported or run.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from pipelens.importer.facts import ImportNote

MAX_FILES = 2_000
MAX_TOTAL_BYTES = 20 * 1024 * 1024
CLONE_TIMEOUT_S = 120
SKIP_DIRS = frozenset(
    {".venv", "venv", ".git", "node_modules", "build", "dist", "__pycache__", ".tox", "site-packages"}
)


class FetchError(Exception):
    """The project cannot be read at all. The message is shown to the user."""


@dataclass
class FetchedProject:
    name: str
    root: Path
    files: list[str]  # paths relative to root, with "/", sorted
    warnings: list[ImportNote] = field(default_factory=list)


def is_git_url(source: str) -> bool:
    """True for 'https://…', 'ssh://…', 'file://…' and 'user@host:repo'."""
    if "://" in source:
        return True
    head, colon, _ = source.partition(":")
    return bool(colon) and "@" in head and "/" not in head


def fetch_project(source: str, imports_dir: Path, import_id: str, include_tests: bool = False) -> FetchedProject:
    """Fetch a folder path or git URL and list its Python files."""
    if is_git_url(source):
        root = clone_repo(source, imports_dir / import_id)
        name = source.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git")
    else:
        root = Path(source).expanduser().resolve()
        if not root.is_dir():
            raise FetchError(f"Not a folder: {source}")
        name = root.name
    files, warnings = list_python_files(root, include_tests)
    if not files:
        raise FetchError("No Python files found.")
    return FetchedProject(name=name or "project", root=root, files=files, warnings=warnings)


def clone_repo(url: str, dest: Path) -> Path:
    """`git clone --depth 1` without prompts and without the command-running 'ext' protocol."""
    if url.startswith("-"):
        raise FetchError("A git URL cannot start with '-'.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "file:git:http:https:ssh"}
    command = ["git", "clone", "--depth", "1", "--single-branch", "--no-tags", "--", url, str(dest)]
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=CLONE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise FetchError(f"git clone took longer than {CLONE_TIMEOUT_S} s.") from None
    except FileNotFoundError:
        raise FetchError("git is not installed.") from None
    if result.returncode != 0:
        raise FetchError(f"git clone failed: {result.stderr.strip()[-500:]}")
    return dest.resolve()


def list_python_files(root: Path, include_tests: bool = False) -> tuple[list[str], list[ImportNote]]:
    """All `.py` files under root, within the size limits. Symlinks are not followed."""
    skip = SKIP_DIRS if include_tests else SKIP_DIRS | {"tests"}
    files: list[str] = []
    warnings: list[ImportNote] = []
    total = 0
    for folder, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        for name in sorted(names):
            if not name.endswith(".py"):
                continue
            path = Path(folder) / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file():
                warnings.append(ImportNote(code="file_skipped", file=rel, message="Skipped: not a regular file."))
                continue
            files.append(rel)
            total += path.stat().st_size
            _check_limits(len(files), total)
    return sorted(files), warnings


def _check_limits(count: int, total_bytes: int) -> None:
    if count > MAX_FILES:
        raise FetchError(f"Project is too big: more than {MAX_FILES} Python files. Import a sub-folder.")
    if total_bytes > MAX_TOTAL_BYTES:
        raise FetchError("Project is too big: more than 20 MB of Python code. Import a sub-folder.")
