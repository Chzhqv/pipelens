"""Steps 2 and 3: parse each file with its language adapter and collect facts.

For every file the adapter of its extension adds modules, classes, functions,
calls and LLM/HTTP calls. Then each adapter links cross-file names once. Whether
a call's target really exists in the project is decided later, in graph.py.

The Python parser lives in `languages/python/parse.py`; its names are re-exported
here so old imports keep working.
"""

from __future__ import annotations

from pipelens.importer import languages
from pipelens.importer.facts import FunctionFact
from pipelens.importer.fetch import FetchedProject
from pipelens.importer.languages.base import Manifests, ParsedProject
from pipelens.importer.languages.python.parse import (  # noqa: F401  (old import paths)
    MAX_TEXT_CHARS,
    FunctionNode,
    is_main_guard,
    iter_definitions,
    module_name,
    read_scripts,
    split_callee,
    walk_body,
    walk_without_defs,
)


def parse_project(project: FetchedProject, types: bool = False) -> ParsedProject:
    """Parse all files. A file that cannot be parsed becomes a warning.

    With `types`, each language's real type tool (if it has one) then refines the call sites; this runs after the ids
    are unique, so a target is told from a twin by its line. It only runs for languages the project has files in."""
    parsed = ParsedProject(name=project.name, warnings=list(project.warnings))
    by_adapter = {adapter.name: adapter for adapter in languages.adapters()}
    for file in project.files:
        adapter = languages.adapter_for(file)
        if adapter is None:  # fetch lists only files some adapter reads
            continue
        adapter.parse_file(project, _manifests(parsed, adapter, project), file, parsed)
    for name, manifests in list(parsed.manifests.items()):
        by_adapter[name].link(project, manifests, parsed)
    _make_ids_unique(parsed)
    if types:
        for name, manifests in list(parsed.manifests.items()):
            parsed.warnings.extend(by_adapter[name].check_types(project, manifests, parsed))
    return parsed


def _manifests(parsed: ParsedProject, adapter: languages.LanguageAdapter, project: FetchedProject) -> Manifests:
    """Read an adapter's manifests once, the first time one of its files is parsed."""
    if adapter.name not in parsed.manifests:
        parsed.manifests[adapter.name] = adapter.read_manifests(project)
    return parsed.manifests[adapter.name]


def _make_ids_unique(parsed: ParsedProject) -> None:
    """Two definitions with one name (e.g. in if/else) get '~2', '~3', …"""
    for facts in (parsed.classes, parsed.functions):
        seen: dict[str, int] = {}
        for fact in facts:
            seen[fact.id] = seen.get(fact.id, 0) + 1
            if seen[fact.id] > 1:
                old_id = fact.id
                fact.id = f"{old_id}~{seen[old_id]}"
                if isinstance(fact, FunctionFact):
                    _move_external_calls(parsed, fact)


def _move_external_calls(parsed: ParsedProject, fact: FunctionFact) -> None:
    """Point the calls of a renamed function (matched by line range) at its new id."""
    for call in parsed.external_calls:
        if call.file == fact.file and fact.line <= call.line <= fact.end_line:
            call.function = fact.id
            call.id = f"call:{fact.id.removeprefix('fn:')}#{call.id.rsplit('#', 1)[1]}"
