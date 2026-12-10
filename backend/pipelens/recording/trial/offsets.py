"""PROTOTYPE (Stage 4 trial): the table of function body offsets a recorder hook needs.

The importer already knows every function's id, file and line span. This adds, from the same
tree-sitter parse, where its body opens and closes (byte offsets into the file as it is on disk), so
the Node load hook and the Rust copy instrumenter need no parser of their own.

    python -m pipelens.recording.trial.offsets <project folder> > offsets.json

Nothing is run; the project is only read.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

from tree_sitter import Node

from pipelens.importer.languages.rust import syntax as rs
from pipelens.importer.languages.typescript.parse import parse_source
from pipelens.importer.fetch import fetch_project
from pipelens.importer.parse import parse_project

TS_FUNCTIONS = {
    "function_declaration", "function_expression", "function", "arrow_function", "method_definition",
    "generator_function_declaration", "generator_function",
}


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
        "constructor": node.type == "method_definition" and (node.child_by_field_name("name") is not None and node.child_by_field_name("name").text == b"constructor"),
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
    entry = {"is_async": "async" in words, "const": "const" in words, "unsafe": "unsafe" in words}
    if body is None:
        return entry | {"body": None}
    return entry | {"body": "block", "open": body.start_byte, "close": body.end_byte - 1}


def build_table(folder: Path) -> dict:
    # The parsed functions, not the FactGraph: the graph drops functions no resolved call reaches
    # (Category::label in the Rust sample, trait impls called through a value), and those are
    # exactly the calls a recording should show as "missed by the map".
    with tempfile.TemporaryDirectory() as scratch:
        parsed = parse_project(fetch_project(str(folder), Path(scratch), "imp_trial", False))
    by_file: dict[str, list] = {}
    for fact in parsed.functions:
        if fact.kind == "module":
            continue
        by_file.setdefault(fact.file, []).append(fact)
    table: dict = {"root": str(folder), "files": {}, "skipped": []}
    for file, facts in sorted(by_file.items()):
        source = (folder / file).read_bytes()
        is_rust = file.endswith(".rs")
        tree = rs.parse(source) if is_rust else parse_source(source, file)
        kinds = {"function_item"} if is_rust else TS_FUNCTIONS
        candidates = [n for n in _walk(tree.root_node) if n.type in kinds]
        rows = []
        for fact in facts:
            node = _pick(candidates, fact.line, fact.end_line)
            if node is None:
                table["skipped"].append({"id": fact.id, "why": "no function node at its lines"})
                continue
            entry = _rs_entry(node) if is_rust else _ts_entry(node)
            if entry["body"] is None:
                table["skipped"].append({"id": fact.id, "why": "no body"})
                continue
            rows.append({"id": fact.id, "name": fact.qualname, "line": fact.line, "end_line": fact.end_line, **entry})
        table["files"][file] = sorted(rows, key=lambda r: r["open"])
        table.setdefault("sha256", {})[file] = hashlib.sha256(source).hexdigest()
    return table


if __name__ == "__main__":
    json.dump(build_table(Path(sys.argv[1]).resolve()), sys.stdout, indent=1)
    sys.stdout.write("\n")
