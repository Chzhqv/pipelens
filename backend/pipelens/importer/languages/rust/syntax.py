"""Small tree-sitter helpers for Rust. Only parsing: nothing is compiled or run."""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache

import tree_sitter
import tree_sitter_rust
from tree_sitter import Node


@cache
def _language() -> tree_sitter.Language:
    return tree_sitter.Language(tree_sitter_rust.language())


def parse(source: bytes) -> tree_sitter.Tree:
    """A new parser per call, so imports running side by side never share one."""
    return tree_sitter.Parser(_language()).parse(source)


def text(node: Node | None) -> str:
    return node.text.decode("utf-8", errors="replace") if node is not None and node.text is not None else ""


def line(node: Node) -> int:
    """1-based, as everywhere in the importer."""
    return node.start_point[0] + 1


def end_line(node: Node) -> int:
    return node.end_point[0] + 1


def field(node: Node | None, name: str) -> Node | None:
    return node.child_by_field_name(name) if node is not None else None


def named(node: Node) -> list[Node]:
    return [child for child in node.named_children if child.type not in ("line_comment", "block_comment")]


def walk(node: Node, stop: frozenset[str] = frozenset()) -> Iterator[Node]:
    """Every node below `node` (not `node` itself), in source order. Does not enter `stop` types."""
    stack = list(reversed(node.children))
    while stack:
        current = stack.pop()
        yield current
        if current.type not in stop:
            stack.extend(reversed(current.children))


def first_error_line(node: Node) -> int | None:
    """The line of the first ERROR or MISSING node, or None."""
    if not node.has_error:
        return None
    for child in walk(node):
        if child.type == "ERROR" or child.is_missing:
            return line(child)
    return line(node)


def unwrap(node: Node | None) -> Node | None:
    """Look through (x), x?, x.await, &x, &mut x."""
    while node is not None and node.type in (
        "parenthesized_expression",
        "try_expression",
        "await_expression",
        "reference_expression",
    ):
        inner = [c for c in named(node)]
        if node.type == "reference_expression":
            node = field(node, "value")
        else:
            node = inner[0] if inner else None
    return node


def path_segments(node: Node | None) -> list[str] | None:
    """`a::b::c` -> ["a", "b", "c"]; `crate`/`self`/`super` kept as words. None for other shapes."""
    if node is None:
        return None
    if node.type in ("identifier", "type_identifier", "field_identifier", "crate", "self", "super"):
        return [text(node)]
    if node.type in ("scoped_identifier", "scoped_type_identifier"):
        name = field(node, "name")
        path = field(node, "path")
        if name is None:
            return None
        if path is None:  # ::std::x
            return [text(name)]
        head = path_segments(path)
        return None if head is None else [*head, text(name)]
    if node.type == "generic_type":
        return path_segments(field(node, "type"))
    if node.type == "generic_function":
        return path_segments(field(node, "function"))
    return None


def string_value(node: Node | None) -> str | None:
    """The value of a plain string literal (raw strings too); None for anything else."""
    if node is None or node.type not in ("string_literal", "raw_string_literal"):
        return None
    parts = [c for c in node.named_children if c.type == "string_content"]
    escapes = [c for c in node.named_children if c.type == "escape_sequence"]
    if escapes:
        return None  # keep it simple: only strings written plainly
    return "".join(text(p) for p in parts)


def compact(node: Node | None) -> str:
    """A callee as a short text: `client.chat().create`, `router::route`, `self.reply`."""
    if node is None:
        return ""
    kind = node.type
    if kind == "field_expression":
        return f"{compact(field(node, 'value'))}.{text(field(node, 'field'))}"
    if kind == "call_expression":
        return f"{compact(field(node, 'function'))}()"
    if kind == "try_expression":
        return compact(unwrap(node)) + "?"
    if kind == "await_expression":
        return compact(unwrap(node)) + ".await"
    if kind in ("generic_function",):
        return compact(field(node, "function"))
    if kind in ("parenthesized_expression", "reference_expression"):
        return compact(unwrap(node))
    if kind == "macro_invocation":
        return text(field(node, "macro")) + "!()"
    return " ".join(text(node).split())[:80]
