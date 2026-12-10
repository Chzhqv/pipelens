"""Where each function body opens and closes, for the Node and Rust recorders (plan "stage 4", decision 1).

The recorders insert a few characters at these byte offsets (on the same lines, so no line moves).
The offsets come from a fresh tree-sitter parse at record time, of **all** parsed functions (not
the pruned FactGraph), so calls the map missed can show. Each file carries its sha256: a recorder
leaves a file alone when its bytes differ from what was parsed, and a file whose functions no
longer match the stored map is left alone with a warning.

Nothing is run; the project is only read.
"""

from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter import Node

from pipelens.importer.facts import FactGraph
from pipelens.importer.fetch import fetch_project
from pipelens.importer.languages.rust import syntax as rs
from pipelens.importer.languages.typescript.parse import parse_source
from pipelens.importer.parse import parse_project

NODE_EXTENSIONS = (".ts", ".mts", ".cts", ".tsx", ".js", ".mjs", ".cjs", ".jsx")
RUST_EXTENSIONS = (".rs",)
TS_FUNCTIONS = {
    "function_declaration", "function_expression", "function", "arrow_function", "method_definition",
    "generator_function_declaration", "generator_function",
}


@dataclass
class OffsetTable:
    """Per file: the functions to record, ordered by body offset, and the file's sha256."""

    root: str
    files: dict[str, list[dict]] = field(default_factory=dict)
    sha256: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def as_json(self) -> dict:
        return {"root": self.root, "files": self.files, "sha256": self.sha256}

    def count(self) -> int:
        return sum(len(rows) for rows in self.files.values())


def _walk(node: Node):
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def _pick(candidates: list[Node], line: int, end_line: int) -> Node | None:
    """The outermost function node that starts on or after the fact's line and ends on its end line."""
    fitting = [n for n in candidates if line <= n.start_point[0] + 1 <= end_line and n.end_point[0] + 1 == end_line]
    return min(fitting, key=lambda n: n.start_byte) if fitting else None


def _ts_entry(node: Node) -> dict:
    body = node.child_by_field_name("body")
    words = {c.type for c in node.children}
    entry = {
        "is_async": "async" in words,
        "generator": "*" in words or "generator" in node.type,
        "arrow": node.type == "arrow_function",
    }
    if body is None:
        return entry | {"body": None}
    if body.type == "statement_block":
        return entry | {"body": "block", "open": body.start_byte, "close": body.end_byte - 1}
    return entry | {"body": "expr", "open": body.start_byte, "close": body.end_byte}


def _rs_entry(node: Node) -> dict:
    body = node.child_by_field_name("body")
    modifiers = next((c for c in node.children if c.type == "function_modifiers"), None)
    words = {c.type for c in modifiers.children} if modifiers is not None else set()
    entry = {"is_async": "async" in words, "const": "const" in words}
    if body is None:
        return entry | {"body": None}
    return entry | {"body": "block", "open": body.start_byte, "close": body.end_byte - 1}


def build_table(root: Path, extensions: tuple[str, ...], graph: FactGraph | None = None) -> OffsetTable:
    """The offsets of every parsed function in files with these extensions.

    With a graph (the stored map), a file whose functions on the map are no longer found at the same
    lines is left out with a warning: it changed since the map was made.
    """
    root = root.resolve()
    with tempfile.TemporaryDirectory() as scratch:
        parsed = parse_project(fetch_project(str(root), Path(scratch), "imp_record", False))
    by_file: dict[str, list] = {}
    for fact in parsed.functions:
        if fact.kind != "module" and fact.file.endswith(extensions):
            by_file.setdefault(fact.file, []).append(fact)
    mapped: dict[str, set[tuple[str, int, int]]] = {}
    for function in graph.functions if graph else []:
        if function.kind != "module" and function.file.endswith(extensions):
            mapped.setdefault(function.file, set()).add((function.id, function.line, function.end_line))
    table = OffsetTable(root=str(root))
    for file in sorted(set(by_file) | set(mapped)):
        facts = by_file.get(file, [])
        now = {(f.id, f.line, f.end_line) for f in facts}
        if file in mapped and not mapped[file] <= now:
            table.warnings.append(f"{file} changed since the map was made; its functions are not recorded.")
            continue
        if not facts:
            continue
        source = (root / file).read_bytes()
        is_rust = file.endswith(".rs")
        tree = rs.parse(source) if is_rust else parse_source(source, file)
        kinds = {"function_item"} if is_rust else TS_FUNCTIONS
        candidates = [n for n in _walk(tree.root_node) if n.type in kinds]
        rows = []
        for fact in facts:
            node = _pick(candidates, fact.line, fact.end_line)
            if node is None:
                continue
            entry = _rs_entry(node) if is_rust else _ts_entry(node)
            if entry["body"] is None:
                continue
            rows.append({"id": fact.id, "name": fact.qualname, "line": fact.line, "end_line": fact.end_line, **entry})
        if rows:
            table.files[file] = sorted(rows, key=lambda r: r["open"])
            table.sha256[file] = hashlib.sha256(source).hexdigest()
    return table
