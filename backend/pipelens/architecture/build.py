"""Build the architecture of a project from its parsed facts and the person's edits."""

from __future__ import annotations

import posixpath
from collections import defaultdict

from pipelens.architecture.edits import Work, apply_edits
from pipelens.architecture.folders import folder_parts
from pipelens.architecture.models import (
    Architecture,
    Coverage,
    Edit,
    Evidence,
    External,
    Link,
    Part,
    PartCounts,
    PartRef,
)
from pipelens.importer.facts import CallEdge, CallSite, Confidence, FunctionFact, ProjectFacts
from pipelens.importer.graph import FunctionIndex
from pipelens.importer.languages.base import ParsedProject

MAX_EVIDENCE = 5
MAX_CALL_EVIDENCE = 3
STRENGTH: dict[str, int] = {"exact": 0, "likely": 1, "unknown": 2}
BIGGEST_FILES = 3


def build_architecture(facts: ProjectFacts, edits: list[Edit] | None = None) -> Architecture:
    """The parts, links, outside calls and coverage of the project, with `edits` applied on top."""
    edits = edits or []
    per_file = _functions_per_file(facts)
    applied = apply_edits(folder_parts(facts.project, facts.files, per_file), edits)
    owner = {f: p.key for p in applied.parts for f in p.files}
    visible = [p for p in applied.parts if not p.hidden]
    shown = {p.key for p in visible}
    return Architecture(
        project=facts.project,
        parts=[_part(p, facts, per_file) for p in visible],
        links=[link for link in _links(facts, owner) if link.source in shown and link.target in shown],
        externals=_externals(facts, owner, shown),
        coverage=coverage(facts),
        hidden_parts=[PartRef(key=p.key, name=p.name) for p in applied.parts if p.hidden],
        edits=edits,
        edits_unmatched=applied.unmatched,
    )


def _functions_per_file(facts: ProjectFacts) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for function in facts.functions:
        counts[function.file] += 1
    return counts


# --------------------------------------------------------------------------- parts


def _part(work: Work, facts: ProjectFacts, per_file: dict[str, int]) -> Part:
    files = sorted(work.files)
    wanted = set(files)
    on_map = set(facts.reachable)
    counts = PartCounts(
        files=len(files),
        functions=sum(per_file.get(f, 0) for f in files),
        classes=sum(1 for c in facts.classes if c.file in wanted),
        on_map=sum(1 for f in facts.functions if f.file in wanted and f.id in on_map),
        external_calls=sum(1 for c in facts.external_calls if c.file in wanted),
    )
    return Part(
        key=work.key,
        name=work.name,
        summary=work.summary if work.summary is not None else _summary(files, per_file),
        kind=work.kind,
        origin=work.origin,
        files=files,
        counts=counts,
    )


def _summary(files: list[str], per_file: dict[str, int]) -> str:
    """Counts and the biggest files: facts only, no guessing what the part is for."""
    functions = sum(per_file.get(f, 0) for f in files)
    text = f"{len(files)} file{'s' if len(files) != 1 else ''}, {functions} function{'s' if functions != 1 else ''}."
    if len(files) > 1:
        biggest = sorted(files, key=lambda f: (-per_file.get(f, 0), f))[:BIGGEST_FILES]
        text += " Biggest: " + ", ".join(posixpath.basename(f) for f in biggest) + "."
    return text


# --------------------------------------------------------------------------- links


def _links(facts: ProjectFacts, owner: dict[str, str]) -> list[Link]:
    file_of = {f.id: f.file for f in facts.functions}
    calls: dict[tuple[str, str], list[tuple[CallEdge, str]]] = defaultdict(list)
    for edge in facts.edges:
        source, target = owner.get(file_of.get(edge.caller, "")), owner.get(file_of.get(edge.callee, ""))
        if source and target and source != target:
            calls[(source, target)].append((edge, file_of[edge.caller]))
    imports: dict[tuple[str, str], list[Evidence]] = defaultdict(list)
    for item in facts.file_imports:
        source, target = owner.get(item.file), owner.get(item.target)
        if source and target and source != target:
            imports[(source, target)].append(
                Evidence(kind="import", caller=item.file, callee=item.target, file=item.file, line=item.line, text=item.text)
            )
    return [_link(key, calls.get(key, []), imports.get(key, [])) for key in sorted(set(calls) | set(imports))]


def _link(key: tuple[str, str], calls: list[tuple[CallEdge, str]], imports: list[Evidence]) -> Link:
    ranked = sorted(calls, key=lambda c: (STRENGTH[c[0].confidence], c[1], c[0].line, c[0].caller, c[0].callee))
    call_evidence = [
        Evidence(kind="call", caller=e.caller, callee=e.callee, file=file, line=e.line, text=e.text) for e, file in ranked
    ]
    imports = sorted(imports, key=lambda e: (e.file, e.line, e.callee))
    take_calls = min(len(call_evidence), max(MAX_CALL_EVIDENCE, MAX_EVIDENCE - len(imports)))
    evidence = call_evidence[:take_calls] + imports[: MAX_EVIDENCE - take_calls]
    weakest: Confidence = max((e.confidence for e, _ in calls), key=lambda c: STRENGTH[c], default="exact")
    return Link(
        source=key[0],
        target=key[1],
        calls=len(calls),
        imports=len(imports),
        confidence=weakest,
        evidence=evidence,
    )


# --------------------------------------------------------------------------- outside calls and coverage


def _externals(facts: ProjectFacts, owner: dict[str, str], shown: set[str]) -> list[External]:
    found: dict[tuple[str, str], list[str]] = defaultdict(list)
    for call in facts.external_calls:
        found[(call.library, call.kind)].append(owner.get(call.file, ""))
    return [
        External(library=library, kind=kind, count=len(keys), parts=sorted({k for k in keys if k in shown}))  # type: ignore[arg-type]
        for (library, kind), keys in sorted(found.items())
    ]


def coverage(facts: ProjectFacts) -> Coverage:
    """How many functions and files there are and what became of every call site written in them."""
    index = FunctionIndex(ParsedProject(name=facts.project, classes=facts.classes, functions=facts.functions))
    kinds = [_site_kind(site, index) for function in facts.functions for site in function.calls]
    linked, outside, untraced = (kinds.count(kind) for kind in ("linked", "outside", "untraced"))
    return Coverage(
        functions=len(facts.functions),
        functions_on_map=len(facts.reachable),
        files=len(facts.files),
        calls=linked + outside + untraced,
        calls_linked=linked,
        calls_outside=outside,
        calls_untraced=untraced,
    )


def _site_kind(site: CallSite, index: FunctionIndex) -> str:
    """'linked' (an edge to a project function), 'outside' (named as a package or global, so no arrow is right), else 'untraced'."""
    if index.resolve_site(site):
        return "linked"
    if site.via == "name" and not site.targets:
        return "outside"
    return "untraced"
