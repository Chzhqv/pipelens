"""Step 1: get the project's Python files.

A folder is read in place. A git URL is cloned (depth 1) into
`<imports_dir>/<import_id>/src/`. Nothing from the project is ever imported or run.

`<imports_dir>/<import_id>/project.json` tells the runner where the project is,
so that "Make runnable" code nodes can import it (PLAN.md 4.2).
"""

from __future__ import annotations

import json
import os
import re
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


# Words in git's output -> what to tell the user. The first match wins.
GIT_HINTS = [
    (
        ("could not read username", "authentication failed", "permission denied (publickey)", "terminal prompts"),
        "The repository is private or the URL is wrong. pipelens cannot ask for a password: "
        "clone it yourself and import the folder.",
    ),
    (
        ("could not resolve host", "failed to connect", "connection refused", "connection timed out"),
        "Could not reach the server. Check the URL and your network connection.",
    ),
    (("not allowed",), "That kind of git URL is not allowed. Use https, ssh, git or file."),
    (("not found", "does not appear to be a git repository", "does not exist"), "There is no repository at that URL."),
]


def check_folder(path: str) -> Path:
    """The folder as an absolute path, or a FetchError saying what is wrong with it."""
    if is_git_url(path):
        raise FetchError(f"'{path}' is a git URL, not a folder. Choose 'Git URL' instead.")
    root = Path(path).expanduser().resolve()
    if not root.exists():
        raise FetchError(f"Folder not found: {root}. Give the full path, for example /home/me/project.")
    if not root.is_dir():
        raise FetchError(f"That is a file, not a folder: {root}. Give the folder that holds the project.")
    if not os.access(root, os.R_OK | os.X_OK):
        raise FetchError(f"No permission to read the folder: {root}")
    return root


def explain_git_error(stderr: str) -> str:
    """git's output as a readable message. Passwords in URLs are hidden."""
    text = re.sub(r"://[^/\s'@]+@", "://***@", stderr.strip())
    hint = next((hint for words, hint in GIT_HINTS if any(w in text.lower() for w in words)), "")
    lines = text.splitlines()
    said = [line for line in lines if line.startswith(("fatal:", "error:"))] or lines[-1:]
    return " ".join(filter(None, ["git clone failed.", hint, f"(git said: {' '.join(said)[:300]})"]))


@dataclass
class FetchedProject:
    name: str
    root: Path
    files: list[str]  # paths relative to root, with "/", sorted
    import_root: Path  # the folder `import x` statements are relative to (goes on sys.path)
    warnings: list[ImportNote] = field(default_factory=list)

    def module_path(self, file: str) -> str:
        """The path of `file` as seen from the import root."""
        if self.import_root == self.root.parent:
            return f"{self.root.name}/{file}"
        if self.import_root == self.root / "src":
            return file.removeprefix("src/")
        return file


def is_git_url(source: str) -> bool:
    """True for 'https://…', 'ssh://…', 'file://…' and 'user@host:repo'."""
    if "://" in source:
        return True
    head, colon, _ = source.partition(":")
    return bool(colon) and "@" in head and "/" not in head


def fetch_project(source: str, imports_dir: Path, import_id: str, include_tests: bool = False) -> FetchedProject:
    """Fetch a folder path or git URL and list its Python files."""
    from_git = is_git_url(source)
    if from_git:
        root = clone_repo(source, imports_dir / import_id / "src")
        name = source.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git")
    else:
        root = check_folder(source)
        name = root.name
    files, warnings = list_python_files(root, include_tests)
    if not files:
        where = "that repository" if from_git else str(root)
        raise FetchError(
            f"No Python files found in {where}. pipelens reads .py files; it skips tests/, .venv, "
            "node_modules, build and dist."
        )
    import_root = find_import_root(root, files, may_be_package=not from_git)
    return FetchedProject(name or "project", root, files, import_root, warnings)


def find_import_root(root: Path, files: list[str], may_be_package: bool) -> Path:
    """Usually the project folder itself. Two exceptions:

    - the chosen folder is a package (has `__init__.py`): its parent. Not for git
      clones, whose folder name says nothing about the package name.
    - a `src/` layout: the `src` folder.
    """
    if may_be_package and "__init__.py" in files and root.name.isidentifier():
        return root.parent
    if any(f.startswith("src/") for f in files) and "src/__init__.py" not in files:
        return root / "src"
    return root


def write_project_file(import_dir: Path, root: Path, python_path: str | None) -> None:
    """Write project.json in one step, so a reader never sees half a file."""
    import_dir.mkdir(parents=True, exist_ok=True)
    temporary = import_dir / "project.json.tmp"
    temporary.write_text(json.dumps({"root": str(root), "python_path": python_path}), encoding="utf-8")
    os.replace(temporary, import_dir / "project.json")


def clone_repo(url: str, dest: Path) -> Path:
    """`git clone --depth 1` without prompts and without the command-running 'ext' protocol."""
    if url.startswith("-"):
        raise FetchError("A git URL cannot start with '-'.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "file:git:http:https:ssh"}
    env["LC_ALL"] = "C"  # English messages, so GIT_HINTS can recognise them
    command = ["git", "clone", "--depth", "1", "--single-branch", "--no-tags", "--", url, str(dest)]
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=CLONE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise FetchError(
            f"git clone took longer than {CLONE_TIMEOUT_S} s. Clone the repository yourself and import the folder."
        ) from None
    except FileNotFoundError:
        raise FetchError("git is not installed. Install git, or import a folder instead.") from None
    if result.returncode != 0:
        raise FetchError(explain_git_error(result.stderr))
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
