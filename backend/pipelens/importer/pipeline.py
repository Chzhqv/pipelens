"""Runs the import steps in order. Used by the CLI and the API."""

from __future__ import annotations

from pathlib import Path

from pipelens.importer.facts import FactGraph
from pipelens.importer.fetch import FetchedProject, fetch_project
from pipelens.importer.graph import build_fact_graph
from pipelens.importer.parse import parse_project


def collect_facts(
    source: str, imports_dir: Path, import_id: str, include_tests: bool = False
) -> tuple[FetchedProject, FactGraph]:
    """Steps 1-6: fetch the project and parse it into a FactGraph. Runs no project code."""
    project = fetch_project(source, imports_dir, import_id, include_tests)
    return project, build_fact_graph(parse_project(project))
