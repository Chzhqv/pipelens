"""Reading source lines of an imported project, never from outside its folder."""

from __future__ import annotations

from pathlib import Path

from pipelens.importer import languages


class OutsideProject(Exception):
    """The asked-for path is not a source file inside the project."""


def resolve_inside(root: Path, file: str) -> Path:
    """`root / file` with '..' and symlinks followed, refused if it leaves the project."""
    try:
        base = root.resolve()
        path = (base / file).resolve()
    except (OSError, ValueError, RuntimeError):  # e.g. a null byte or a symlink loop
        raise OutsideProject("Bad path.") from None
    if not path.is_relative_to(base):
        raise OutsideProject("The path must stay inside the project.")
    if languages.adapter_for(path.name) is None:
        raise OutsideProject(f"Only {languages.files_word()} files can be read.")
    return path


def read_lines(path: Path) -> list[str]:
    """The lines of a source file, numbered the way its parser numbers them (1-based)."""
    adapter = languages.adapter_for(path.name)
    if adapter is None:
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        text = adapter.read_text(path)
    return text.removesuffix("\n").split("\n")
