"""`switch` and `if / else if` on a name in TypeScript and JavaScript."""

from __future__ import annotations

from collections.abc import Iterable

from tree_sitter import Node

from pipelens.importer.facts import Choice
from pipelens.importer.languages.choices import Arm, Test, both, if_choices, in_order, is_constant, switch_choice
from pipelens.importer.languages.typescript import detect
from pipelens.importer.languages.typescript.syntax import children, end_line_of, line_of, short, text_of, unwrap


def ts_choices(nodes: Iterable[Node]) -> list[Choice]:
    """The choices among `nodes`, the nodes of one function."""
    found: list[Choice | None] = []
    chains: dict[int, list[list[Arm]]] = {}  # id of the block -> its `if`s
    for node in nodes:
        if node.type == "switch_statement":
            found.append(_switch(node))
        elif node.type == "if_statement" and node.parent is not None and node.parent.type != "else_clause":
            chains.setdefault(node.parent.id, []).append(_chain(node))
    for block in chains.values():
        found += if_choices(block)
    return in_order(choice for choice in found if choice is not None)


def _switch(node: Node) -> Choice | None:
    value, body = unwrap(node.child_by_field_name("value")), node.child_by_field_name("body")
    if value is None or body is None:
        return None
    on, arms = short(value), []
    labels: list[str] = []
    start: int | None = None  # the first of several `case`s that share one body
    cases = [c for c in children(body) if c.type in ("switch_case", "switch_default")]
    for case in cases:
        start = start or line_of(case)
        label = _label(case.child_by_field_name("value"))
        labels += [label] if label and label not in labels else []
        if not case.children_by_field_name("body") and case is not cases[-1]:
            continue
        arms.append(Arm(Test(on, tuple(labels)), start, end_line_of(case), end_line_of(case)))
        labels, start = [], None
    return switch_choice(on, arms)


def _chain(node: Node) -> list[Arm]:
    arms: list[Arm] = []
    current: Node | None = node
    while current is not None:
        arms.append(_arm(_test(current.child_by_field_name("condition")), current, current.child_by_field_name("consequence")))
        otherwise = current.child_by_field_name("alternative")
        inner = next(iter(children(otherwise)), None) if otherwise is not None else None
        current = inner if inner is not None and inner.type == "if_statement" else None
        if otherwise is not None and inner is not None and current is None:
            arms.append(_arm(Test(), otherwise, inner))
    return arms


def _arm(test: Test, start: Node, body: Node | None) -> Arm:
    body = body or start
    inside = children(body) if body.type == "statement_block" else [body]
    last = end_line_of(inside[-1]) if inside else line_of(start)
    return Arm(test, line_of(start), end_line_of(body), last)


def _test(node: Node | None) -> Test:
    node = unwrap(node)
    if node is None or node.type != "binary_expression":
        return Test()
    operator = text_of(node.child_by_field_name("operator"))
    left, right = unwrap(node.child_by_field_name("left")), unwrap(node.child_by_field_name("right"))
    if left is None or right is None:
        return Test()
    if operator == "||":
        return both(_test(left), _test(right))
    if operator in ("===", "=="):
        for value, name in ((left, right), (right, left)):
            label = _label(name)
            if label and value.type not in ("string", "template_string") and not _is_typeof(value):
                return Test(short(value), (label,))
    return Test()


def _is_typeof(node: Node) -> bool:
    """`typeof x === "string"` asks what a value is, not which way to go."""
    return node.type == "unary_expression" and text_of(node).startswith("typeof")


def _label(node: Node | None) -> str | None:
    """A string, or the last part of a named constant."""
    node = unwrap(node)
    if node is None:
        return None
    if node.type in ("string", "template_string"):
        plain = all(c.type != "template_substitution" for c in node.named_children)
        return detect.string_value(node) or None if plain else None
    if node.type not in ("identifier", "member_expression"):
        return None
    parts = text_of(node).replace("?.", ".").split(".")
    return parts[-1] if all(p.isidentifier() for p in parts) and is_constant(parts) else None
