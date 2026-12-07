"""Shared bits for the importer tests."""

from pathlib import Path

from pipelens.importer.facts import FactGraph
from pipelens.importer.pipeline import collect_facts

REPO_ROOT = Path(__file__).resolve().parents[3]
SUPPORT_BOT = REPO_ROOT / "samples" / "support_bot"
NO_ENTRY_LIB = REPO_ROOT / "samples" / "no_entry_lib"


def facts_of(folder: Path) -> FactGraph:
    _, graph = collect_facts(str(folder), folder / "_unused_imports_dir", "imp_test")
    return graph


def write_project(root: Path, files: dict[str, str]) -> Path:
    """Make a throwaway project from {relative path: source}."""
    for name, source in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
    return root


def edge_set(graph: FactGraph) -> set[tuple[str, str, str]]:
    """{(caller, callee, confidence)} without the 'fn:' prefix."""
    return {(e.caller.removeprefix("fn:"), e.callee.removeprefix("fn:"), e.confidence) for e in graph.edges}
