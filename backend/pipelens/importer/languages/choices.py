"""Where code goes one of several ways by a name. The part all languages share.

Each language's `choices.py` reads its own syntax into `Arm`s; the rules for what counts as a `Choice` are here:
at least three branches with a name, and no two branches on one line (a call is known by its line only).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace

from pipelens.importer.facts import Branch, Choice

MIN_LABELLED = 3


@dataclass(frozen=True)
class Test:
    """What one condition compares: `cmd == "a" or cmd == "b"` -> on "cmd", labels ["a", "b"]."""

    on: str | None = None  # None: not a comparison with a name
    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class Arm:
    """One branch as written."""

    test: Test
    line: int
    end_line: int
    last_line: int  # where its last statement ends; before `end_line` when a "}" stands on a line of its own


def is_constant(parts: list[str]) -> bool:
    """Does a dotted name read like a named constant (`Kind.Post`, `POST`) and not like a variable?"""
    if len(parts) == 1:
        return len(parts[0]) > 1 and parts[0].isupper()
    return any(part[:1].isupper() for part in parts)


def both(left: Test, right: Test) -> Test:
    """`left or right`: still a comparison by name when both sides look at the same value."""
    if left.on is None or left.on != right.on:
        return Test()
    return Test(left.on, tuple(dict.fromkeys(left.labels + right.labels)))


def switch_choice(on: str, arms: list[Arm]) -> Choice | None:
    """A `switch` or `match`."""
    return _choice(on, arms)


def if_choices(chains: list[list[Arm]]) -> list[Choice]:
    """The choices among the `if`s of one block; a chain is one `if` with its `else if`s and `else`.

    A chain with three names is a choice of its own. What is left counts together: `if (cmd === "a") return a();`
    three times in a row says the same.
    """
    found: list[Choice | None] = []
    rest: dict[str, list[Arm]] = {}
    for chain in map(_end_before_the_next, chains):
        named = [arm for arm in chain if arm.test.labels]
        counts = Counter(arm.test.on for arm in named)
        on, count = counts.most_common(1)[0] if counts else (None, 0)
        if on is not None and count >= MIN_LABELLED:
            found.append(_choice(on, chain))
            continue
        for arm in named:
            rest.setdefault(arm.test.on or "", []).append(arm)
    found += [_choice(on, arms) for on, arms in rest.items()]
    return [choice for choice in found if choice is not None]


def in_order(choices: Iterable[Choice]) -> list[Choice]:
    """By line; of two that start together, the outer one first."""
    return sorted(choices, key=lambda c: (c.line, -c.end_line))


def _choice(on: str, arms: list[Arm]) -> Choice | None:
    branches = [
        Branch(labels=list(arm.test.labels) if arm.test.on == on else [], line=arm.line, end_line=arm.end_line)
        for arm in arms
    ]
    if sum(bool(b.labels) for b in branches) < MIN_LABELLED:
        return None
    if any(a.end_line >= b.line for a, b in zip(branches, branches[1:])):
        return None
    return Choice(on=on, line=branches[0].line, end_line=branches[-1].end_line, branches=branches)


def _end_before_the_next(chain: list[Arm]) -> list[Arm]:
    """In `} else if (...) {` the closing brace stands on the next branch's line: the branch ends above it."""
    return [
        replace(arm, end_line=after.line - 1) if arm.last_line < after.line <= arm.end_line else arm
        for arm, after in zip(chain, chain[1:])
    ] + chain[-1:]
