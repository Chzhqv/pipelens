"""Which files of a project its own `.gitignore` files ignore. Reads only those files and never runs git.

Only the rules inside the project count: not a `.gitignore` above it, not `.git/info/exclude`, not the
user's global git settings. git keeps a file that is already committed even when a rule matches it;
this module looks at the rules alone.

The patterns are matched as bytes, as git does, and follow git's `wildmatch`. Each becomes one regular
expression made of atomic groups, so a pattern with many stars cannot make the match slow.
"""

from __future__ import annotations

import os
import re
import stat
import string
from dataclasses import dataclass, field
from pathlib import Path

NAME = ".gitignore"
MAX_BYTES = 128 * 1024  # a larger .gitignore is not read

IN_NAME = rb"[^/]*?"  # what "*" matches
FOLDERS = rb"(?:[^/]*/)*?"  # what "**/" matches: any number of folders, also none
ANYTHING = rb".*?"  # what "**" matches at the end

# The ASCII characters of [:alpha:] and its like. git's "space" has no vertical tab or form feed.
CLASSES = {
    "alnum": string.ascii_letters + string.digits,
    "alpha": string.ascii_letters,
    "blank": " \t",
    "cntrl": "".join(map(chr, [*range(32), 127])),
    "digit": string.digits,
    "graph": string.ascii_letters + string.digits + string.punctuation,
    "lower": string.ascii_lowercase,
    "print": string.ascii_letters + string.digits + string.punctuation + " ",
    "punct": string.punctuation,
    "space": " \t\n\r",
    "upper": string.ascii_uppercase,
    "xdigit": string.hexdigits,
}


class _BadPattern(Exception):
    """git would never match this pattern (an unclosed "[", a "\\" at the end)."""


@dataclass(frozen=True)
class Rule:
    """One line of a `.gitignore`."""

    regex: re.Pattern[bytes]
    negated: bool  # "!pattern": do not ignore after all
    dirs_only: bool  # "pattern/"
    by_name: bool  # no "/" inside: matched against the last part of the path, at any depth


@dataclass
class GitIgnore:
    """The rules met so far. `enter` each folder from the top down, then ask about what is in it."""

    root: Path
    unread: list[tuple[str, str]] = field(default_factory=list)  # (.gitignore path, why it was not read)
    _rules: dict[str, tuple[tuple[int, list[Rule]], ...]] = field(default_factory=dict)

    def enter(self, folder: str) -> None:
        """Read the `.gitignore` of a folder, given relative to the root ("" is the root)."""
        above = self._rules.get(folder.rpartition("/")[0], ()) if folder else ()
        prefix = f"{folder}/" if folder else ""
        try:
            rules = parse_rules(_read(self.root / folder / NAME))
        except FileNotFoundError:
            rules = []
        except (OSError, ValueError) as exc:
            self.unread.append((prefix + NAME, str(exc) if isinstance(exc, ValueError) else "it cannot be opened"))
            rules = []
        self._rules[folder] = ((len(os.fsencode(prefix)), rules), *above) if rules else above

    def ignores(self, path: str, is_dir: bool) -> bool:
        """Is this path ignored? Its folder must have been entered, so no folder above it is ignored."""
        raw = os.fsencode(path)
        name = raw.rpartition(b"/")[2]
        for skip, rules in self._rules.get(path.rpartition("/")[0], ()):  # the deepest file decides first
            inside = raw[skip:]
            for rule in reversed(rules):  # and in a file, the last line that matches
                if (is_dir or not rule.dirs_only) and rule.regex.match(name if rule.by_name else inside):
                    return not rule.negated
        return False


def _read(path: Path) -> bytes:
    """The bytes of a `.gitignore`. ValueError says why a file is left unread."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode):
        raise ValueError("it is a symlink")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("it is not a regular file")
    with path.open("rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"it is larger than {MAX_BYTES // 1024} KB")
    return data


def parse_rules(data: bytes) -> list[Rule]:
    """The rules of a `.gitignore`, in order. A line git would never match gives no rule."""
    rules = (_parse_line(line) for line in data.removeprefix(b"\xef\xbb\xbf").split(b"\n"))
    return [rule for rule in rules if rule]


def _parse_line(line: bytes) -> Rule | None:
    if line.startswith(b"#"):
        return None
    pattern = _without_trailing_spaces(line.removesuffix(b"\r"))
    negated = pattern.startswith(b"!")
    pattern = pattern[negated:]
    dirs_only = pattern.endswith(b"/")
    pattern = pattern.removesuffix(b"/")
    by_name = b"/" not in pattern
    pattern = pattern.removeprefix(b"/")
    if not pattern:
        return None
    try:
        return Rule(re.compile(_regex(pattern), re.DOTALL), negated, dirs_only, by_name)
    except (_BadPattern, re.error, OverflowError, RecursionError):
        return None


def _without_trailing_spaces(line: bytes) -> bytes:
    """Spaces at the end do not count, except one written as "\\ "."""
    kept = line.rstrip(b" ")
    backslashes = len(kept) - len(kept.rstrip(b"\\"))
    return kept + b" " if backslashes % 2 and len(kept) < len(line) else kept


def _regex(pattern: bytes) -> bytes:
    """The pattern as a regular expression for the whole path.

    The text between two stars takes the first place where it fits: a later place would leave less for
    the rest. So each piece is an atomic group "(?>...)" and is never tried again at another place.
    """
    chunks = [(b"", [b""])]  # one chunk per "**": (what "**" matches, the pieces between single stars)
    for kind, text in _tokens(pattern):
        pieces = chunks[-1][1]
        if kind == "char":
            pieces[-1] += text
        elif kind == "star":
            pieces.append(b"")
        else:
            chunks.append((text, [b""]))
    chunks[-1][1][-1] += rb"\Z"
    return b"".join(
        b"(?>" + deep + pieces[0] + b"".join(b"(?>" + IN_NAME + piece + b")" for piece in pieces[1:]) + b")"
        for deep, pieces in chunks
    )


def _tokens(pattern: bytes) -> list[tuple[str, bytes]]:
    """("char", regex of one character), ("star", b"") or ("deep", regex of a "**")."""
    found: list[tuple[str, bytes]] = []
    special = re.search(rb"[*?\[\\]", pattern)
    first_special = special.start() if special else len(pattern)
    at = 0
    while at < len(pattern):
        char = pattern[at : at + 1]
        if char == b"*":
            end = at
            while pattern[end : end + 1] == b"*":
                end += 1
            # git compares the text before the first special character by itself, so a "**" right
            # after that text counts as one at the start of the pattern.
            opens = at == first_special or pattern[at - 1 : at] == b"/"
            if end - at > 1 and opens and pattern[end : end + 1] == b"/":
                found.append(("deep", FOLDERS))
                end += 1
            elif end - at > 1 and opens and (end == len(pattern) or pattern[end : end + 2] == b"\\/"):
                found.append(("deep", ANYTHING))
            else:
                found.append(("star", b""))
            at = end
        elif char == b"?":
            found.append(("char", rb"[^/]"))
            at += 1
        elif char == b"[":
            members, at = _char_class(pattern, at + 1)
            text = b"".join(b"\\x%02x" % byte for byte in sorted(members))
            found.append(("char", b"[" + text + b"]" if members else rb"(?!)"))
        else:
            if char == b"\\":
                at += 1
                char = _byte(pattern, at)
            found.append(("char", re.escape(char)))
            at += 1
    return found


def _byte(pattern: bytes, at: int) -> bytes:
    if at >= len(pattern):
        raise _BadPattern
    return pattern[at : at + 1]


def _char_class(pattern: bytes, at: int) -> tuple[set[int], int]:
    """The bytes a "[...]" matches (never "/"), and the place after its "]". `at` is after the "["."""
    negated = pattern[at : at + 1] in (b"!", b"^")
    at += negated
    members: set[int] = set()
    start: int | None = None  # the character before, which a "-" makes the start of a range
    first = True
    while first or _byte(pattern, at) != b"]":  # a "]" in the first place is an ordinary character
        first = False
        char = _byte(pattern, at)
        if char == b"[" and pattern[at + 1 : at + 2] == b":":
            end = pattern.find(b"]", at + 2)
            if end < 0:
                raise _BadPattern
            if end > at + 2 and pattern[end - 1 : end] == b":":
                name = pattern[at + 2 : end - 1].decode("latin-1")
                if name not in CLASSES:
                    raise _BadPattern
                members.update(CLASSES[name].encode())
                start, at = None, end + 1
                continue
        is_range = char == b"-" and start is not None and pattern[at + 1 : at + 2] not in (b"", b"]")
        if is_range:
            at += 1
            char = _byte(pattern, at)
        if char == b"\\":
            at += 1
            char = _byte(pattern, at)
        if is_range:
            members.update(range(start, char[0] + 1))
            start = None
        else:
            members.add(char[0])
            start = char[0]
        at += 1
    if negated:
        members = set(range(256)) - members
    return members - {ord("/")}, at + 1
