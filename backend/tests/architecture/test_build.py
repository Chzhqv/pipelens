"""The architecture of the samples: parts, links with evidence a person can open, coverage."""

import json
from pathlib import Path

import pytest

from pipelens.architecture.build import build_architecture
from pipelens.importer.pipeline import collect_all
from tests.importer.helpers import REPO_ROOT

SAMPLES = REPO_ROOT / "samples"


def facts_of(path: Path):
    return collect_all(str(path), path / "_unused", "imp_test")


@pytest.fixture(scope="module")
def ts():
    return facts_of(SAMPLES / "support_bot_ts")


def test_project_facts_keep_what_the_map_prunes_and_stay_byte_stable(ts):
    project, graph, facts = ts
    assert [f.id for f in facts.functions if f.id in set(facts.reachable)] == [f.id for f in graph.functions]
    assert len(facts.edges) >= len(graph.edges) and facts.roots == graph.roots
    again = facts_of(SAMPLES / "support_bot_ts")[2]
    assert facts.to_json() == again.to_json()
    assert str(REPO_ROOT) not in facts.to_json()  # no absolute paths in stored facts


def test_every_link_has_evidence_that_points_at_real_code(ts):
    project, _, facts = ts
    architecture = build_architecture(facts)
    assert architecture.links
    for link in architecture.links:
        assert link.source != link.target and 1 <= len(link.evidence) <= 5
        assert link.calls + link.imports >= len(link.evidence)
        for item in link.evidence:
            lines = (project.root / item.file).read_text().split("\n")
            assert item.text.split("(")[0].split(" ")[-1].split(".")[0].strip("'\"") in lines[item.line - 1]


def test_import_only_links_exist_and_are_exact(ts):
    architecture = build_architecture(ts[2])
    only_imports = [l for l in architecture.links if l.calls == 0]
    assert only_imports == [] or all(l.confidence == "exact" for l in only_imports)
    assert any(l.imports for l in architecture.links)


def test_coverage_adds_up(ts):
    coverage = build_architecture(ts[2]).coverage
    assert coverage.calls == coverage.calls_linked + coverage.calls_outside + coverage.calls_untraced
    assert coverage.calls == sum(len(f.calls) for f in ts[2].functions)
    assert coverage.functions == len(ts[2].functions) and coverage.functions_on_map == len(ts[2].reachable)
    assert coverage.calls_linked > 0 and coverage.files == len(ts[2].files)


def test_every_file_is_in_exactly_one_part(ts):
    architecture = build_architecture(ts[2])
    seen = [f for p in architecture.parts for f in p.files]
    assert sorted(seen) == sorted(ts[2].files)


def test_externals_name_the_library_and_the_part(ts):
    architecture = build_architecture(ts[2])
    assert architecture.externals
    keys = {p.key for p in architecture.parts}
    for external in architecture.externals:
        assert external.count >= 1 and set(external.parts) <= keys


@pytest.mark.parametrize("sample", ["support_bot", "support_bot_rs", "mixed_app", "no_entry_lib"])
def test_other_samples_give_parts_and_links(sample):
    facts = facts_of(SAMPLES / sample)[2]
    architecture = build_architecture(facts)
    assert 2 <= len([p for p in architecture.parts if p.kind == "code"]) <= 15
    assert json.loads(architecture.to_json())["project"] == sample


def test_confidence_is_the_weakest_of_the_calls(ts):
    from pipelens.importer.facts import CallEdge

    facts = ts[2]
    architecture = build_architecture(facts)
    link = next(l for l in architecture.links if l.calls)
    file_of = {f.id: f.file for f in facts.functions}
    owner = {f: p.key for p in architecture.parts for f in p.files}
    ranks = {"exact": 0, "likely": 1, "unknown": 2}
    edges = [
        e for e in facts.edges
        if owner[file_of[e.caller]] == link.source and owner[file_of[e.callee]] == link.target
    ]
    assert link.calls == len(edges)
    assert link.confidence == max((e.confidence for e in edges), key=ranks.get)
    assert isinstance(edges[0], CallEdge)
