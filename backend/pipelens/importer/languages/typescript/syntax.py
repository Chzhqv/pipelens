"""Small tree-sitter helpers for TypeScript and JavaScript. Only parsing: nothing is built or run."""

from __future__ import annotations

from tree_sitter import Node

MAX_TEXT_CHARS = 120
WRAPPERS = frozenset({"parenthesized_expression", "await_expression", "non_null_expression", "as_expression",
                      "satisfies_expression", "type_assertion"})


def text_of(node: Node | None) -> str:
    return (node.text or b"").decode("utf-8", errors="replace") if node is not None else ""


def short(node: Node) -> str:
    return " ".join(text_of(node).split())[:MAX_TEXT_CHARS]


def line_of(node: Node) -> int:
    return node.start_point.row + 1


def end_line_of(node: Node) -> int:
    return node.end_point.row + 1


def children(node: Node) -> list[Node]:
    """Named children, without comments and without parts that did not parse."""
    return [c for c in node.named_children if c.type not in ("comment", "ERROR")]


def unwrap(node: Node | None) -> Node | None:
    while node is not None and node.type in WRAPPERS:
        inner = children(node)
        node = inner[0] if inner else None
    return node
