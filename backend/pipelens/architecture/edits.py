"""The person's edits: stored per project, applied in order on top of the folder parts.

An edit that matches nothing in this import is kept in the list and reported, never dropped in silence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from pipelens.architecture.folders import Seed
from pipelens.architecture.models import (
    Edit,
    HideEdit,
    MergeEdit,
    MoveEdit,
    PartKind,
    PartOrigin,
    RenameEdit,
    SummaryEdit,
    UnmatchedEdit,
)


def project_key(source: str) -> str:
    """The same project gives the same key: a git URL without a trailing '/', '.git' or host capitals, else the folder's full path."""
    if "://" in source:
        parts = urlsplit(source.strip())
        host = parts.netloc.rpartition("@")
        netloc = f"{host[0]}{host[1]}{host[2].lower()}"
        path = parts.path.rstrip("/").removesuffix(".git").rstrip("/")
        return urlunsplit((parts.scheme.lower(), netloc, path, "", ""))
    head, colon, rest = source.strip().partition(":")
    if colon and "@" in head and "/" not in head:  # git@host:owner/repo.git
        user, at, host = head.partition("@")
        return f"{user}{at}{host.lower()}:{rest.rstrip('/').removesuffix('.git').rstrip('/')}"
    return str(Path(source).expanduser().resolve())


@dataclass
class Work:
    """A part while edits are applied."""

    key: str
    name: str
    kind: PartKind
    origin: PartOrigin
    files: set[str]
    summary: str | None = None  # None: made from the files at the end
    hidden: bool = False
    path: str = ""


@dataclass
class Applied:
    parts: list[Work]
    unmatched: list[UnmatchedEdit] = field(default_factory=list)


def apply_edits(seeds: list[Seed], edits: list[Edit]) -> Applied:
    """The folder parts with every edit applied in order."""
    parts = [Work(s.key, s.name, s.kind, "folder", set(s.files), path=s.path) for s in seeds]
    state = Applied(parts)
    gone: dict[str, str] = {}
    for index, edit in enumerate(edits):
        reason = _apply(state, edit, gone)
        if reason:
            state.unmatched.append(UnmatchedEdit(index=index, edit=edit, reason=reason))
    return state


def _find(parts: list[Work], key: str) -> Work | None:
    return next((p for p in parts if p.key == key), None)


def _missing(key: str, gone: dict[str, str]) -> str:
    return f"The part '{key}' {gone.get(key, 'does not exist in this import')}."


def _apply(state: Applied, edit: Edit, gone: dict[str, str]) -> str | None:
    """Apply one edit. None if it matched; else why it did not."""
    if isinstance(edit, (RenameEdit, SummaryEdit, HideEdit)):
        part = _find(state.parts, edit.part)
        if part is None:
            return _missing(edit.part, gone)
        if isinstance(edit, RenameEdit):
            part.name = edit.name.strip()
        elif isinstance(edit, SummaryEdit):
            part.summary = edit.summary.strip()
        else:
            part.hidden = True
        return None
    if isinstance(edit, MergeEdit):
        return _merge(state, edit, gone)
    return _move(state, edit, gone)


def _merge(state: Applied, edit: MergeEdit, gone: dict[str, str]) -> str | None:
    keys = list(dict.fromkeys(edit.parts))
    found = [_find(state.parts, k) for k in keys]
    absent = [k for k, p in zip(keys, found) if p is None]
    if absent:
        return "; ".join(_missing(k, gone) for k in absent) + " Nothing was merged."
    if edit.into not in keys:
        return f"'into' ('{edit.into}') must be one of the parts to merge."
    target = _find(state.parts, edit.into)
    assert target is not None
    for part in found:
        if part is not None and part is not target:
            target.files |= part.files
            state.parts.remove(part)
            gone[part.key] = f"was merged into '{target.key}'"
    return None


def _move(state: Applied, edit: MoveEdit, gone: dict[str, str]) -> str | None:
    if (edit.to is None) == (edit.to_new is None):
        return "A move needs exactly one of 'to' and 'to_new'."
    path = edit.path.strip().removeprefix("./").strip("/")
    moving = {f for p in state.parts for f in p.files if f == path or f.startswith(path + "/")}
    if not moving:
        return f"No file in the parts is '{path}' or under it."
    target = _find(state.parts, edit.to) if edit.to is not None else _human_part(state, edit.to_new or "")
    if target is None:
        return _missing(edit.to or "", gone)
    for part in list(state.parts):
        if part is not target and part.files & moving:
            part.files -= moving
            if not part.files:
                state.parts.remove(part)
                gone[part.key] = f"was emptied: its files were moved to '{target.key}'"
    target.files |= moving
    return None


def _human_part(state: Applied, name: str) -> Work:
    """The person's part with this name; made the first time it is asked for."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "part"
    key = f"human:{slug}"
    found = _find(state.parts, key)
    if found is None:
        found = Work(key, name.strip(), "code", "human", set())
        state.parts.append(found)
    return found
