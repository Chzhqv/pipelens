"""Put the compiler's answers on the parser's call sites.

A call site is matched by its exact position: file, line, column (the parser notes it in `FileInfo.positions`,
in UTF-16 units as the compiler counts) and the callee text, which tells `a.b().c()` from the `a.b()` inside it.
The compiler's answer replaces what the parser worked out (`via` becomes "checked" when the target is certain,
"typed" when it is one of several, as for an interface method). A site where the parser already has the same
targets stays as it is, and so does a site the compiler has no answer for. A target that is not a function the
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
    unchanged: int = 0  # sites where the parser had the same targets already
    outside: int = 0  # unresolved sites now known to be outside the project (built-ins)


def _norm(text: str) -> str:
    return " ".join(text.split())[:MAX_TEXT_CHARS]


def _sites_by_position(out: ParsedProject) -> dict[tuple[str, int, int, str], CallSite]:
    found: dict[tuple[str, int, int, str], CallSite] = {}
    manifests = out.manifests.get("typescript")
    for file, info in sorted(getattr(manifests, "infos", {}).items()):
        for site, line, column in info.positions:
            found[(file, line, column, _norm(site.text))] = site
    return found


def apply_answers(out: ParsedProject, result: CheckerResult, *, kinds: tuple[str, ...] = ("call", "new", "value")) -> Applied:
    """Set `targets` and `via` of the call sites the compiler answered for. Getters and setters have no site."""
    known: dict[tuple[str, str], list[tuple[str, int]]] = defaultdict(list)
    for f in out.functions:
        known[(f.file, f.qualname)].append((f.id.removeprefix("fn:"), f.line))
    sites = _sites_by_position(out)
    applied = Applied()
    for call in result.calls:
        if call.kind not in kinds:
            continue
        applied.answers += 1
        site = sites.get((call.file, call.line, call.col, _norm(call.text)))
        if site is None:
            applied.unmatched += 1
            continue
        applied.matched += 1
        _set_site(site, call, known, applied)
    return applied


def _pick(candidates: list[tuple[str, int]], line: int) -> str | None:
    """The function of that name at the compiler's line; the only one of that name; else none (two the same name)."""
    if len(candidates) == 1:
        return candidates[0][0]
    same_line = [dotted for dotted, at in candidates if at == line]
    return same_line[0] if len(same_line) == 1 else None


def _set_site(site: CallSite, call: CheckedCall, known: dict[tuple[str, str], list[tuple[str, int]]], applied: Applied) -> None:
    if call.outside and not call.targets:
        if site.via == "unresolved" and not site.targets:
            site.via = "name"  # a built-in: known, not part of the project
            applied.outside += 1
        return
    targets = []
    for t in call.targets:
        dotted = _pick(known.get((t.file, t.qualname), []), t.line)
        if dotted is None:
            applied.dropped_targets += 1
        elif dotted not in targets:
            targets.append(dotted)
    if not targets:
        return
    if sorted(site.targets) == sorted(targets):
        applied.unchanged += 1  # the parser already had them: the site stays as it is, `via` too
        return
    applied.set_targets += 1
    applied.new_links += 0 if site.targets else 1
    site.targets = targets
    site.via = "checked" if call.certain else "typed"  # type: ignore[assignment]
