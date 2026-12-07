"""Reading source lines of an imported project, never from outside its folder."""

from __future__ import annotations

import tokenize
from pathlib import Path


class OutsideProject(Exception):
    """The asked-for path is not a Python file inside the project."""


def resolve_inside(root: Path, file: str) -> Path:
    """`root / file` with '..' and symlinks followed, refused if it leaves the project."""
    try:
        base = root.resolve()
        path = (base / file).resolve()
    except (OSError, ValueError, RuntimeError):  # e.g. a null byte or a symlink loop
        raise OutsideProject("Bad path.") from None
    if not path.is_relative_to(base):
        raise OutsideProject("The path must stay inside the project.")
    if path.suffix != ".py":
        raise OutsideProject("Only Python files can be read.")
    return path


def read_lines(path: Path) -> list[str]:
    """The lines of a Python file, numbered the same way `ast` numbers them."""
    try:
        with tokenize.open(path) as handle:  # respects a '# coding:' line
            text = handle.read()
    except (SyntaxError, UnicodeDecodeError, LookupError):
        text = path.read_text(encoding="utf-8", errors="replace")
    return text.removesuffix("\n").split("\n")
