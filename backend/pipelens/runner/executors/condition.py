"""Condition node: check simple rules, send the value down `true` or `false`.

No Python `eval`. A rule whose path does not exist is false.
"""

from __future__ import annotations

import operator
import re
from typing import Any

from pipelens.flow.schema import ConditionNode, ConditionRule
from pipelens.runner.context import RunContext
from pipelens.runner.errors import NodeError

MISSING = object()
ORDERINGS = {">": operator.gt, "<": operator.lt, ">=": operator.ge, "<=": operator.le}


def lookup(value: Any, path: str) -> Any:
    """Follow a dotted path like "items.0.name". Empty path = the value itself."""
    for part in path.split(".") if path else []:
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return MISSING
    return value


def _equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) != isinstance(b, bool):  # Python says True == 1; we do not
        return False
    return a == b


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _order(a: Any, op: str, b: Any) -> bool:
    """Compare numbers (numeric strings count) or two strings."""
    if _is_number(a) or _is_number(b):
        try:
            return ORDERINGS[op](float(a), float(b))
        except (TypeError, ValueError):
            pass
    elif isinstance(a, str) and isinstance(b, str):
        return ORDERINGS[op](a, b)
    raise NodeError("validation", f"Cannot compare {a!r} {op} {b!r}.")


def _contains(container: Any, item: Any) -> bool:
    if isinstance(container, str):
        return str(item) in container
    if isinstance(container, list):
        return any(_equal(element, item) for element in container)
    if isinstance(container, dict):
        return item in container
    return False


def _matches(text: Any, pattern: Any) -> bool:
    try:
        return isinstance(text, str) and re.search(str(pattern), text) is not None
    except re.error as exc:
        raise NodeError("validation", f"Bad regular expression {pattern!r}: {exc}") from exc


def check_rule(value: Any, rule: ConditionRule) -> bool:
    found = lookup(value, rule.path)
    if rule.op == "exists":
        return found is not MISSING and found is not None
    if found is MISSING:
        return False
    match rule.op:
        case "==":
            return _equal(found, rule.value)
        case "!=":
            return not _equal(found, rule.value)
        case "contains":
            return _contains(found, rule.value)
        case "matches":
            return _matches(found, rule.value)
        case _:
            return _order(found, rule.op, rule.value)


async def run(node: ConditionNode, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    value = inputs.get("value")
    combine = all if node.settings.combine == "all" else any
    passed = combine(check_rule(value, rule) for rule in node.settings.rules)
    return {"true": value} if passed else {"false": value}
