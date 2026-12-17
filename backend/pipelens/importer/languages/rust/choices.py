"""`match` and `if / else if` on a name in Rust."""

from __future__ import annotations

from collections.abc import Iterable

from tree_sitter import Node

from pipelens.importer.facts import Choice
from pipelens.importer.languages.choices import Arm, Test, both, if_choices, in_order, is_constant, switch_choice
from pipelens.importer.languages.rust import syntax as rs

LOOK_THROUGH = frozenset({"Some", "Ok", "Err"})  # in `Some("add")` and `Some(Cmd::Add)` the name is inside


def rust_choices(nodes: Iterable[Node]) -> list[Choice]:
    """The choices among `nodes`, the nodes of one function."""
    found: list[Choice | None] = []
    chains: dict[int, list[list[Arm]]] = {}  # id of the block -> its `if`s
    for node in nodes:
        if node.type == "match_expression":
            found.append(_match(node))
        elif node.type == "if_expression" and node.parent is not None and node.parent.type != "else_clause":
            statement = node.parent if node.parent.type == "expression_statement" else node
            if statement.parent is not None:
                chains.setdefault(statement.parent.id, []).append(_chain(node))
    for block in chains.values():
        found += if_choices(block)
    return in_order(choice for choice in found if choice is not None)


def _match(node: Node) -> Choice | None:
    value, body = rs.field(node, "value"), rs.field(node, "body")
    if value is None or body is None:
        return None
    on = rs.compact(value)
    arms = []
    for arm in (c for c in rs.named(body) if c.type == "match_arm"):
        pattern = rs.field(arm, "pattern")
        inner = next(iter(rs.named(pattern)), None) if pattern is not None else None
        labels = tuple(dict.fromkeys(_labels(inner)))
        arms.append(Arm(Test(on, labels), rs.line(arm), rs.end_line(arm), rs.end_line(arm)))
    return switch_choice(on, arms)


def _labels(pattern: Node | None) -> list[str]:
    if pattern is None:
        return []
    if pattern.type == "or_pattern":
        return [label for part in rs.named(pattern) for label in _labels(part)]
    if pattern.type in ("captured_pattern", "reference_pattern"):  # `c @ Cmd::Add`, `&Cmd::Add`
        parts = rs.named(pattern)
        return _labels(parts[-1]) if parts else []
    if pattern.type in ("tuple_struct_pattern", "struct_pattern"):
        path = rs.field(pattern, "type")
        segments = rs.path_segments(path) or []
        if segments and segments[-1] in LOOK_THROUGH:
            inside = [c for c in rs.named(pattern) if c != path]
            return _labels(inside[0]) if len(inside) == 1 else []
        return segments[-1:]
    label = _label(pattern)
    return [label] if label else []


def _label(node: Node) -> str | None:
    """A string, or the last part of a constant or an enum variant."""
    node = rs.unwrap(node) or node
    text = rs.string_value(node)
    if text is not None:
        return text or None
    if node.type == "identifier":  # a small letter is a new variable, `None` is no name
        name = rs.text(node)
        return name if name[:1].isupper() and name != "None" else None
    segments = rs.path_segments(node) if node.type == "scoped_identifier" else None
    return segments[-1] if segments and is_constant(segments) else None


def _chain(node: Node) -> list[Arm]:
    arms: list[Arm] = []
    current: Node | None = node
    while current is not None:
        arms.append(_arm(_test(rs.field(current, "condition")), current, rs.field(current, "consequence")))
        otherwise = rs.field(current, "alternative")
        inner = next(iter(rs.named(otherwise)), None) if otherwise is not None else None
        current = inner if inner is not None and inner.type == "if_expression" else None
        if otherwise is not None and inner is not None and current is None:
            arms.append(_arm(Test(), otherwise, inner))
    return arms


def _arm(test: Test, start: Node, body: Node | None) -> Arm:
    body = body or start
    inside = rs.named(body) if body.type == "block" else [body]
    last = rs.end_line(inside[-1]) if inside else rs.line(start)
    return Arm(test, rs.line(start), rs.end_line(body), last)


def _test(node: Node | None) -> Test:
    node = rs.unwrap(node)
    if node is None or node.type != "binary_expression":
        return Test()
    operator, left, right = rs.text(rs.field(node, "operator")), rs.field(node, "left"), rs.field(node, "right")
    if left is None or right is None:
        return Test()
    if operator == "||":
        return both(_test(left), _test(right))
    if operator == "==":
        for value, name in ((left, right), (right, left)):
            label = _compared(name)
            if label and rs.string_value(rs.unwrap(value)) is None:
                return Test(rs.compact(value), (label,))
    return Test()


def _compared(node: Node) -> str | None:
    """Like a pattern, `Some("add")` included, which is a call when it is compared with `==`."""
    node = rs.unwrap(node) or node
    if node.type == "call_expression" and rs.text(rs.field(node, "function")) in LOOK_THROUGH:
        arguments = rs.named(node.child_by_field_name("arguments"))
        return _label(arguments[0]) if len(arguments) == 1 else None
    if node.type == "identifier" and not is_constant([rs.text(node)]):
        return None
    return _label(node)
