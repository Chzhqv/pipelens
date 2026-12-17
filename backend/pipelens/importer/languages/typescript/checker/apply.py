"""Put the compiler's answers on the parser's call sites.

A call site is matched by its file, its line and the callee text as written, and by order when the same text
appears twice on a line (the parser has no column). The compiler's answer replaces what the parser worked out
(`via` becomes "checked" when the target is certain, "typed" when it is one of several, as for an
interface method); a site the compiler has no answer for stays as it is. A target that is not a function the
parser found is dropped: no guess.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from pipelens.importer.facts import CallSite
from pipelens.importer.languages.base import ParsedProject
from pipelens.importer.languages.typescript.checker.runner import CheckedCall, CheckerResult

MAX_TEXT_CHARS = 120  # as the parser cuts the callee text


@dataclass
class Applied:
    answers: int = 0
    matched: int = 0  # answers that found their call site
    set_targets: int = 0  # sites that got targets from the compiler
    new_links: int = 0  # of those, sites that had no target before
    unmatched: int = 0
    dropped_targets: int = 0  # targets that are not functions of the parse


def _norm(text: str) -> str:
    return " ".join(text.split())[:MAX_TEXT_CHARS]


def _sites_by_position(out: ParsedProject) -> dict[tuple[str, int, str], list[CallSite]]:
    found: dict[tuple[str, int, str], list[CallSite]] = defaultdict(list)
    for module in out.modules:
        for site in module.entry_calls:
            found[(module.file, site.line, _norm(site.text))].append(site)
    for function in out.functions:
        for site in function.calls:
            found[(function.file, site.line, _norm(site.text))].append(site)
    return found


def apply_answers(out: ParsedProject, result: CheckerResult, *, kinds: tuple[str, ...] = ("call", "new", "value")) -> Applied:
    """Set `targets` and `via` of the call sites the compiler answered for. Getters and setters have no site."""
    known = {(f.file, f.qualname): f.id.removeprefix("fn:") for f in out.functions}
    sites = _sites_by_position(out)
    used: dict[tuple[str, int, str], int] = defaultdict(int)
    applied = Applied()
    for call in result.calls:
        if call.kind not in kinds:
            continue
        applied.answers += 1
        key = (call.file, call.line, _norm(call.text))
        found = sites.get(key, [])
        index = used[key]
        used[key] += 1
        if index >= len(found):
            applied.unmatched += 1
            continue
        applied.matched += 1
        _set_site(found[index], call, known, applied)
    return applied


def _set_site(site: CallSite, call: CheckedCall, known: dict[tuple[str, str], str], applied: Applied) -> None:
    targets = []
    for t in call.targets:
        dotted = known.get((t.file, t.qualname))
        if dotted is None:
            applied.dropped_targets += 1
        elif dotted not in targets:
            targets.append(dotted)
    if not targets:
        return
    applied.set_targets += 1
    applied.new_links += 0 if site.targets else 1
    site.targets = targets
    site.via = "checked" if call.certain else "typed"  # type: ignore[assignment]
