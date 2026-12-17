"""Runs the import steps in order. Used by the CLI and the API."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pipelens.flow.schema import Flow
from pipelens.flow.validate import validate_flow
from pipelens.importer import languages
from pipelens.importer.facts import FactGraph, FileImport, ImportNote, ProjectFacts
from pipelens.importer.fetch import FetchedProject, fetch_project, write_project_file
from pipelens.importer.graph import analyse, build_fact_graph, build_project_facts
from pipelens.importer.name import LlmComplete, name_steps
from pipelens.importer.languages.base import ParsedProject
from pipelens.importer.parse import parse_project
from pipelens.importer.to_flow import to_flow


LANGUAGE_NAMES = {"python": "Python", "typescript": "TypeScript", "javascript": "JavaScript"}


def _files_word(files: list[str]) -> str:
    """'Python' when every file is Python (and so on for one language), else 'source'."""
    found = sorted({languages.language_of(file) for file in files})
    if len(found) != 1:
        return "source"
    return LANGUAGE_NAMES.get(found[0], found[0].capitalize())


@dataclass
class ImportResult:
    graph: FactGraph
    flow: Flow
    warnings: list[ImportNote]
    project_facts: ProjectFacts | None = None


def new_import_id() -> str:
    return f"imp_{uuid.uuid4().hex[:12]}"


def collect_facts(
    source: str,
    imports_dir: Path,
    import_id: str,
    include_tests: bool = False,
    after_fetch: Callable[[FetchedProject], None] = lambda project: None,
    types: bool = False,
) -> tuple[FetchedProject, FactGraph]:
    """Steps 1-6: fetch the project and parse it into a FactGraph. Runs no project code.

    `types`: also ask each language's type tool (the TypeScript compiler) about the calls. Off by default."""
    project, graph, _ = collect_all(source, imports_dir, import_id, include_tests, after_fetch, types)
    return project, graph


def collect_all(
    source: str,
    imports_dir: Path,
    import_id: str,
    include_tests: bool = False,
    after_fetch: Callable[[FetchedProject], None] = lambda project: None,
    types: bool = False,
) -> tuple[FetchedProject, FactGraph, ProjectFacts]:
    """Like `collect_facts`, and also the facts of the whole project (not only what the map reaches)."""
    project = fetch_project(source, imports_dir, import_id, include_tests)
    after_fetch(project)
    parsed = parse_project(project, types)
    found = analyse(parsed)
    facts = build_project_facts(parsed, project.files, _file_imports(project, parsed), found)
    return project, build_fact_graph(parsed, found), facts


def _file_imports(project: FetchedProject, parsed: ParsedProject) -> list[FileImport]:
    """What each language adapter knows about which project file imports which."""
    found: list[FileImport] = []
    for adapter in languages.adapters():
        if adapter.name in parsed.manifests:
            found += adapter.file_imports(project, parsed.manifests[adapter.name], parsed)
    return found


async def import_project(
    source: str,
    imports_dir: Path,
    import_id: str,
    *,
    include_snippets: bool = False,
    include_tests: bool = False,
    types: bool = False,
    python_path: str | None = None,
    llm: LlmComplete | None = None,
    on_status: Callable[[str], None] = lambda status: None,
) -> ImportResult:
    """All steps: facts, then names, then the map flow.

    Writes `<imports_dir>/<import_id>/project.json` once the project is fetched.
    `on_status` is told "parsing" and then "naming" as the work moves on.
    """

    def save_location(project: FetchedProject) -> None:
        write_project_file(imports_dir / import_id, project.import_root, python_path)

    on_status("parsing")
    # Cloning and parsing block, so they run in a thread to keep the server responsive.
    project, graph, facts = await asyncio.to_thread(
        collect_all, source, imports_dir, import_id, include_tests, save_location, types
    )
    on_status("naming")
    source_root = project.root if include_snippets else None
    naming = await name_steps(graph, llm=llm, source_root=source_root)
    flow = to_flow(graph, naming.steps, import_id)
    errors = validate_flow(flow)
    if errors:  # would be a bug in to_flow
        raise RuntimeError(f"The importer made an invalid map: {errors[0].message}")
    warnings = graph.warnings + naming.warnings
    if not graph.functions:
        count, word = len(project.files), _files_word(project.files)
        message = f"Nothing to show: no functions or API calls were found in {count} {word} file(s)."
        warnings.append(ImportNote(code="empty", message=message))
    return ImportResult(graph=graph, flow=flow, warnings=warnings, project_facts=facts)
