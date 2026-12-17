"""The folder rule: split the project's files into about 8-15 code parts, plus one part for tests and one for tooling.

It knows nothing about the project. Start with the whole project as one part. While there are fewer than
MIN_PARTS code parts, open the part with the most functions: its big subfolders and big files become parts of their
own, and everything small stays together in one part named after the folder (key 'dir:<folder>'). Never more than
MAX_PARTS. A folder or file opened as a part keeps the same key on a re-import, so edits can find it again.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field

from pipelens.architecture.models import PartKind

MIN_PARTS = 8
MAX_PARTS = 15
SMALL_SHARE = 0.015  # a folder or file smaller than this share of all code functions is not a part on its own
MIN_UNIT = 2  # ... and never smaller than this many functions

TEST_DIRS = frozenset({"test", "tests", "__tests__", "spec", "specs", "e2e", "__mocks__", "fixtures", "testdata"})
# Tooling folders count at the top of the project (an app's own `src/agent/tools` is code); `scripts` anywhere.
TOOLING_DIRS = frozenset(
    {"scripts", "script", "tools", "tooling", "bench", "benches", "benchmark", "benchmarks", "examples", "example", "samples", "sample", "demo", "demos",
     "docs", "doc", "ci", ".github", ".husky", "migrations", "e2e-tools"}
)
TEST_MARKS = (".test.", ".spec.", "_test.", "_spec.")
TOOLING_MARKS = (".config.", ".conf.")
TOOLING_NAMES = frozenset({"setup.py", "conftest.py", "noxfile.py", "fabfile.py", "gulpfile.js", "gruntfile.js"})


@dataclass
class Seed:
    """A part before the person's edits. `path` is its folder or file ('' for the whole project)."""

    key: str
    path: str
    kind: PartKind
    files: list[str]
    rest: bool = False
    name: str = ""


@dataclass
class _Node:
    """A folder with its code files."""

    path: str
    files: dict[str, int] = field(default_factory=dict)  # file directly in this folder -> functions
    children: dict[str, _Node] = field(default_factory=dict)

    def weight(self) -> int:
        return sum(self.files.values()) + sum(c.weight() for c in self.children.values())

    def all_files(self) -> list[str]:
        found = list(self.files)
        for child in self.children.values():
            found += child.all_files()
        return sorted(found)


@dataclass
class _Region:
    """A part being decided. `node` is a folder, or None for a single file."""

    key: str
    path: str
    files: list[str]
    weight: int
    node: _Node | None = None  # set while the region can still be opened
    rest: bool = False  # what is left of a folder after its big parts were opened


def file_kind(path: str) -> PartKind:
    """'tests' for test files and test folders, 'tooling' for scripts, docs and config files, else 'code'."""
    parts = path.lower().split("/")
    name = parts[-1]
    if any(p in TEST_DIRS for p in parts[:-1]) or name.startswith("test_") or any(m in name for m in TEST_MARKS):
        return "tests"
    top_folder = parts[0] in TOOLING_DIRS and len(parts) > 1
    if top_folder or "scripts" in parts[:-1] or name in TOOLING_NAMES or any(m in name for m in TOOLING_MARKS):
        return "tooling"
    return "code"


def folder_parts(project: str, files: list[str], functions_per_file: dict[str, int]) -> list[Seed]:
    """The parts of the folder rule, in a fixed order: code parts by key, then tooling, then tests."""
    kinds = {f: file_kind(f) for f in files}
    if all(k != "code" for k in kinds.values()):  # a project that lives in a folder named 'scripts'
        kinds = {f: "code" for f in files}
    code = sorted(f for f in files if kinds[f] == "code")
    seeds = [_seed(r) for r in _split(code, functions_per_file)]
    for kind, name in (("tooling", "Tooling"), ("tests", "Tests")):
        found = sorted(f for f in files if kinds[f] == kind)
        if found:
            seeds.append(Seed(kind, "", kind, found, name=name))  # type: ignore[arg-type]
    return _name_apart(seeds, project)


def _split(code: list[str], per_file: dict[str, int]) -> list[_Region]:
    if not code:
        return []
    root = _tree(code, per_file)
    total = root.weight()
    small = max(MIN_UNIT, round(total * SMALL_SHARE))
    regions = [_Region("dir:.", "", root.all_files(), total, root)]
    while len(regions) < MIN_PARTS:
        openable = [r for r in regions if r.node is not None and r.weight >= 2 * small]
        if not openable:
            break
        biggest = max(openable, key=lambda r: (r.weight, [-ord(c) for c in r.key]))
        opened = _open(biggest, small, MAX_PARTS - (len(regions) - 1))
        if opened is None:
            biggest.node = None  # nothing in it is big enough to be a part
            continue
        regions[regions.index(biggest) : regions.index(biggest) + 1] = opened
    return sorted(regions, key=lambda r: r.key)


def _tree(code: list[str], per_file: dict[str, int]) -> _Node:
    root = _Node("")
    for file in code:
        node = root
        folder = posixpath.dirname(file)
        for part in folder.split("/") if folder else []:
            path = f"{node.path}/{part}" if node.path else part
            node = node.children.setdefault(part, _Node(path))
        node.files[file] = per_file.get(file, 0)
    return root


def _open(region: _Region, small: int, room: int) -> list[_Region] | None:
    """The region as its big folders and files plus what is left, or None if nothing in it is big enough.

    `room` is how many parts the region may turn into. If there are too many big ones, the smallest join the rest.
    """
    node = region.node
    assert node is not None
    units = [
        _Region(f"dir:{child.path}", child.path, child.all_files(), child.weight(), child)
        for child in node.children.values()
    ] + [_Region(f"file:{f}", f, [f], count) for f, count in node.files.items()]
    big = sorted((u for u in units if u.weight >= small), key=lambda u: (-u.weight, u.key))
    while big and len(big) + (len(big) < len(units)) > room:
        big.pop()
    if not big:
        return None
    chosen = {u.key for u in big}
    rest = [u for u in units if u.key not in chosen]
    opened = sorted(big, key=lambda u: u.key)
    if rest:
        files = sorted(f for u in rest for f in u.files)
        opened.append(_Region(region.key, region.path, files, sum(u.weight for u in rest), None, rest=True))
    return opened


def _seed(region: _Region) -> Seed:
    return Seed(region.key, region.path, "code", region.files, region.rest)


def _name_apart(seeds: list[Seed], project: str) -> list[Seed]:
    """A name per part: the folder's own name, with more of its path while two parts share a name."""
    depth = {s.key: 1 for s in seeds if s.kind == "code"}
    while True:
        names = {s.key: _name(s, project, depth[s.key]) for s in seeds if s.kind == "code"}
        clash = [k for k, n in names.items() if list(names.values()).count(n) > 1 and depth[k] < _segments(k)]
        if not clash:
            break
        for key in clash:
            depth[key] += 1
    for seed in seeds:
        seed.name = names[seed.key] if seed.kind == "code" else seed.name
    return seeds


def _segments(key: str) -> int:
    return len(key.split(":", 1)[1].strip(".").split("/")) if key.startswith(("dir:", "file:")) else 1


def _name(seed: Seed, project: str, depth: int) -> str:
    base = "/".join(seed.path.split("/")[-depth:]) if seed.path else project
    return f"{base} (other)" if seed.rest else base
