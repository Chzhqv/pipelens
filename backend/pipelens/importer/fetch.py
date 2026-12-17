"""Step 1: get the project's source files (every extension a language adapter reads).

A folder is read in place, without what its own `.gitignore` files ignore. A git URL is cloned (depth 1) into
`<imports_dir>/<import_id>/src/`. Nothing from the project is ever imported or run.

`<imports_dir>/<import_id>/project.json` tells the runner where the project is,
so that "Make runnable" code nodes can import it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from pipelens.importer import languages
from pipelens.importer.facts import ImportNote
from pipelens.importer.gitignore import GitIgnore
from pipelens.importer.languages.base import HEAD_BYTES
from pipelens.importer.languages.python.adapter import find_import_root, module_path

MAX_FILES = 2_000  # source files of all languages together
MAX_TOTAL_BYTES = 20 * 1024 * 1024
MAX_NAMED_FOLDERS = 5  # ignored folders named in the warning
CLONE_TIMEOUT_S = 120
SKIP_DIRS = frozenset({".git", "node_modules", "build", "dist"})  # plus each adapter's skip_dirs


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
    import_root: Path  # the folder Python `import x` statements are relative to (goes on sys.path)
    warnings: list[ImportNote] = field(default_factory=list)

    def module_path(self, file: str) -> str:
        """The path of a Python `file` as seen from the import root."""
        return module_path(self.root, self.import_root, file)


def is_git_url(source: str) -> bool:
    """True for 'https://…', 'ssh://…', 'file://…' and 'user@host:repo'."""
    if "://" in source:
        return True
    head, colon, _ = source.partition(":")
    return bool(colon) and "@" in head and "/" not in head


def fetch_project(source: str, imports_dir: Path, import_id: str, include_tests: bool = False) -> FetchedProject:
    """Fetch a folder path or git URL and list its source files."""
    from_git = is_git_url(source)
    if from_git:
        root = clone_repo(source, imports_dir / import_id / "src")
        name = source.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git")
    else:
        root = check_folder(source)
        name = root.name
    # A clone holds only committed files, and git does not ignore those even when a rule matches them.
    use_gitignore = not from_git and not _is_in_own_clone(root)
    files, warnings, left_out = _list_files(root, include_tests, use_gitignore)
    if not files:
        where = "that repository" if from_git else str(root)
        raise FetchError(" ".join(filter(None, [_no_files_message(where), left_out.message()])))
    import_root = find_import_root(root, files, may_be_package=not from_git)
    return FetchedProject(name or "project", root, files, import_root, warnings)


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


def _no_files_message(where: str) -> str:
    word = languages.files_word()
    if word == "Python":  # the wording from before other languages (tests pin it)
        return (
            f"No Python files found in {where}. pipelens reads .py files; it skips tests/, .venv, "
            "node_modules, build and dist."
        )
    return (
        f"No source files found in {where}. pipelens reads {', '.join(languages.extensions())} files; "
        "it skips tests, tool folders (.venv, node_modules, build, dist, ...) and generated files."
    )


def _is_in_own_clone(root: Path) -> bool:
    """Is this (a folder in) the clone of an earlier import? A recording reads that folder again and must
    find the same files. Told by the `project.json` the import wrote beside its `src/`."""
    for folder in (root, *root.parents):
        if folder.name != "src":
            continue
        try:
            info = json.loads((folder.parent / "project.json").read_bytes())
            if "python_path" in info and Path(info["root"]).is_relative_to(folder):
                return True
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            continue
    return False


@dataclass
class _LeftOut:
    """What `.gitignore` files kept out of an import."""

    files: int = 0  # ignored source files in folders that are not ignored
    folders: list[tuple[int, int, str]] = field(default_factory=list)  # (source files, folders, path)

    def add_folder(self, root: Path, rel: str, skip: frozenset[str], include_tests: bool) -> None:
        """Look at the names directly inside an ignored folder, and no deeper."""
        try:
            with os.scandir(root / rel) as entries:
                found = [(e.name, e.is_dir(follow_symlinks=False), e.is_file(follow_symlinks=False)) for e in entries]
        except OSError:
            return
        sources = sum(is_file and _is_wanted(f"{rel}/{name}", include_tests) for name, _, is_file in found)
        inner = sum(is_dir and name not in skip for name, is_dir, _ in found)
        if sources or inner:
            self.folders.append((sources, inner, rel))

    def message(self) -> str:
        """One or more sentences for the user. "" if nothing that matters was left out."""
        counts = []
        if self.folders:
            counts.append(_count(len(self.folders), "folder"))
        if self.files:
            counts.append(_count(self.files, "source file"))
        if not counts:
            return ""
        text = f"Left out because the project's .gitignore ignores them: {' and '.join(counts)}."
        if self.folders:
            biggest = sorted(self.folders, key=lambda f: (-f[0], -f[1], f[2]))
            named = [_describe_folder(*folder) for folder in biggest[:MAX_NAMED_FOLDERS]]
            more = len(biggest) - len(named)
            named += [f"and {more} more"] if more else []
            text += (
                f" Folders: {', '.join(named)}. Only the top level of these folders was looked at, so they may "
                "hold more. To read one of them, import that folder by itself."
            )
        return text


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def _describe_folder(sources: int, inner: int, rel: str) -> str:
    holds = [_count(n, word) for n, word in ((sources, "source file"), (inner, "folder")) if n]
    return f"{rel}/ ({' and '.join(holds)} inside)"


def _is_wanted(rel: str, include_tests: bool) -> bool:
    """Does an adapter read this file, and is it no test file (unless those are asked for)?"""
    adapter = languages.adapter_for(rel.rpartition("/")[2])
    return adapter is not None and (include_tests or not adapter.is_test_file(rel))


def list_source_files(root: Path, include_tests: bool = False) -> tuple[list[str], list[ImportNote]]:
    """All files some language adapter reads, within the size limits. Symlinks are not followed.

    What the project's own `.gitignore` files ignore is left out, with one warning for all of it.
    An adapter's `skip_file` reason becomes a warning; test files and folders are skipped
    silently unless `include_tests`.
    """
    files, warnings, _ = _list_files(root, include_tests, use_gitignore=True)
    return files, warnings


def _list_files(root: Path, include_tests: bool, use_gitignore: bool) -> tuple[list[str], list[ImportNote], _LeftOut]:
    """`list_source_files`, and what `.gitignore` files left out."""
    adapters = languages.adapters()
    skip = SKIP_DIRS.union(*(a.skip_dirs for a in adapters))
    if not include_tests:
        skip = skip.union(*(a.test_dirs for a in adapters))
    ignore = GitIgnore(root)
    left_out = _LeftOut()
    files: list[str] = []
    warnings: list[ImportNote] = []
    total = 0
    for folder, dirs, names in os.walk(root, followlinks=False):
        inside = Path(folder).relative_to(root).as_posix()
        prefix = "" if inside == "." else f"{inside}/"
        if use_gitignore:
            ignore.enter(prefix.removesuffix("/"))
        keep = []
        for name in sorted(d for d in dirs if d not in skip):
            if ignore.ignores(prefix + name, is_dir=True) and not (Path(folder) / name).is_symlink():
                left_out.add_folder(root, prefix + name, skip, include_tests)
            else:
                keep.append(name)
        dirs[:] = keep
        for name in sorted(names):
            adapter = languages.adapter_for(name)
            if adapter is None:
                continue
            path = Path(folder) / name
            rel = prefix + name
            if ignore.ignores(rel, is_dir=False):
                left_out.files += _is_wanted(rel, include_tests)
                continue
            if path.is_symlink() or not path.is_file():
                warnings.append(ImportNote(code="file_skipped", file=rel, message="Skipped: not a regular file."))
                continue
            if not include_tests and adapter.is_test_file(rel):
                continue
            reason = adapter.skip_file(rel, _head(path))
            if reason:
                warnings.append(ImportNote(code="file_skipped", file=rel, message=f"Skipped: {reason}"))
                continue
            files.append(rel)
            total += path.stat().st_size
            _check_limits(len(files), total)
    for rel, reason in ignore.unread:
        message = f"This .gitignore was not read, because {reason}. Files it ignores may be in the import."
        warnings.append(ImportNote(code="file_skipped", file=rel, message=message))
    if left_out.message():
        warnings.append(ImportNote(code="file_skipped", message=left_out.message()))
    return sorted(files), warnings, left_out


def list_python_files(root: Path, include_tests: bool = False) -> tuple[list[str], list[ImportNote]]:
    """Old name of `list_source_files`."""
    return list_source_files(root, include_tests)


def _head(path: Path) -> bytes:
    """The first bytes of a file, for an adapter's skip rules. b"" if it cannot be read."""
    try:
        with path.open("rb") as handle:
            return handle.read(HEAD_BYTES)
    except OSError:
        return b""


def _check_limits(count: int, total_bytes: int) -> None:
    if count > MAX_FILES:
        raise FetchError(f"Project is too big: more than {MAX_FILES} source files. Import a sub-folder.")
    if total_bytes > MAX_TOTAL_BYTES:
        raise FetchError("Project is too big: more than 20 MB of source code. Import a sub-folder.")
