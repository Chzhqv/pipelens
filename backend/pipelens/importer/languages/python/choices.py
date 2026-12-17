"""`match` and `if / elif` on a name in Python."""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterable, Iterator

from pipelens.importer.facts import Choice
from pipelens.importer.languages.choices import Arm, Test, both, if_choices, in_order, is_constant, switch_choice

_WITH_BLOCKS = (ast.stmt, ast.ExceptHandler, ast.match_case)


def python_choices(body: list[ast.stmt], nodes: Iterable[ast.AST], text: Callable[[ast.AST], str]) -> list[Choice]:
    """The choices among `nodes`, the nodes of one function; `body` is its outermost block."""
    nodes = [n for n in nodes if isinstance(n, _WITH_BLOCKS)]
    if not any(isinstance(n, (ast.If, ast.Match)) for n in nodes):
        return []
    found: list[Choice | None] = []
    links = {id(n.orelse[0]) for n in nodes if isinstance(n, ast.If) and _is_elif(n)}
    for node in nodes:
        if isinstance(node, ast.Match):
            found.append(switch_choice(text(node.subject), [_case_arm(case, text(node.subject)) for case in node.cases]))
    for block in [body, *_blocks(nodes)]:
        chains = [_chain(s, text) for s in block if isinstance(s, ast.If) and id(s) not in links]
        found += if_choices(chains)
    return in_order(choice for choice in found if choice is not None)


def _blocks(nodes: list[ast.AST]) -> Iterator[list[ast.stmt]]:
    """Every list of statements inside these nodes."""
    for node in nodes:
        for name in ("body", "orelse", "finalbody"):
            block = getattr(node, name, None)
            if isinstance(block, list) and block:
                yield block


def _is_elif(node: ast.If) -> bool:
    """`elif` and `else: if` give the same tree, but only `elif` starts in the column of its `if`."""
    return len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If) and node.orelse[0].col_offset == node.col_offset


def _case_arm(case: ast.match_case, on: str) -> Arm:
    end = case.body[-1].end_lineno or case.body[-1].lineno
    return Arm(Test(on, tuple(dict.fromkeys(_pattern_labels(case.pattern)))), case.pattern.lineno, end, end)


def _pattern_labels(pattern: ast.pattern) -> list[str]:
    if isinstance(pattern, ast.MatchValue):
        label = _label(pattern.value)
        return [label] if label else []
    if isinstance(pattern, ast.MatchOr):
        return [label for part in pattern.patterns for label in _pattern_labels(part)]
    if isinstance(pattern, ast.MatchAs) and pattern.pattern is not None:
        return _pattern_labels(pattern.pattern)
    return []


def _chain(node: ast.If, text: Callable[[ast.AST], str]) -> list[Arm]:
    arms: list[Arm] = []
    while True:
        arms.append(_block_arm(_test(node.test, text), node.lineno, node.body))
        if not _is_elif(node):
            break
        node = node.orelse[0]  # type: ignore[assignment]
    if node.orelse:
        arms.append(_block_arm(Test(), node.orelse[0].lineno, node.orelse))
    return arms


def _block_arm(test: Test, line: int, body: list[ast.stmt]) -> Arm:
    end = body[-1].end_lineno or body[-1].lineno
    return Arm(test, line, end, end)


def _test(node: ast.expr, text: Callable[[ast.AST], str]) -> Test:
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        found = _test(node.values[0], text)
        for value in node.values[1:]:
            found = both(found, _test(value, text))
        return found
    if not isinstance(node, ast.Compare) or len(node.ops) != 1:
        return Test()
    left, right = node.left, node.comparators[0]
    if isinstance(node.ops[0], ast.In) and isinstance(right, (ast.Tuple, ast.List, ast.Set)):
        labels = [_label(item) for item in right.elts]
        return Test(text(left), tuple(dict.fromkeys(filter(None, labels)))) if labels and all(labels) else Test()
    if isinstance(node.ops[0], ast.Eq):
        for value, name in ((left, right), (right, left)):
            label = _label(name)
            if label and not isinstance(value, ast.Constant):
                return Test(text(value), (label,))
    return Test()


def _label(node: ast.expr) -> str | None:
    """A string, or the last part of a named constant."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.insert(0, node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.insert(0, node.id)
    return parts[-1] if is_constant(parts) else None
