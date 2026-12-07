"""M6: the facts found in the sample projects.

If the sample or the fact format changes on purpose, rewrite the snapshot with:
    .venv/bin/python -m pipelens.importer.cli samples/support_bot --facts \
        > backend/tests/importer/support_bot.facts.json
"""

import shutil
from pathlib import Path

from tests.importer.helpers import NO_ENTRY_LIB, SUPPORT_BOT, edge_set, facts_of

SNAPSHOT = Path(__file__).with_name("support_bot.facts.json")


def test_facts_match_snapshot():
    assert facts_of(SUPPORT_BOT).to_json() == SNAPSHOT.read_text()


def test_llm_and_http_calls_with_file_and_line():
    calls = {(c.kind, c.library, c.file, c.line) for c in facts_of(SUPPORT_BOT).external_calls}
    assert calls == {
        ("llm_call", "openai", "support_bot/classify.py", 12),
        ("llm_call", "anthropic", "support_bot/answer.py", 13),
        ("http_call", "requests", "support_bot/tools.py", 18),
    }


def test_reported_lines_hold_the_calls():
    for call in facts_of(SUPPORT_BOT).external_calls:
        line = (SUPPORT_BOT / call.file).read_text().splitlines()[call.line - 1]
        assert call.api.split(".")[-1] + "(" in line


def test_literal_model_is_extracted():
    models = {c.library: c.kwargs.get("model") for c in facts_of(SUPPORT_BOT).external_calls}
    assert models == {"openai": "gpt-4o-mini", "anthropic": "claude-haiku-5-5", "requests": None}


def test_getattr_dispatch_is_unknown_and_everything_else_exact():
    graph = facts_of(SUPPORT_BOT)
    unknown = [e for e in graph.edges if e.confidence == "unknown"]
    assert {(e.caller, e.text, e.line) for e in unknown} == {("fn:support_bot.router.route", "getattr", 22)}
    assert {e.callee.rsplit(".", 1)[1] for e in unknown} == {"handle_billing", "handle_shipping", "handle_other"}
    assert all(e.confidence == "exact" for e in graph.edges if e not in unknown)


def test_entry_point_is_main():
    graph = facts_of(SUPPORT_BOT)
    assert not graph.no_entry_points
    assert [r.function for r in graph.roots] == ["fn:support_bot.main.main"]
    assert "project script 'support-bot'" in graph.roots[0].reasons


def test_syntax_error_is_a_warning_not_a_crash(tmp_path):
    project = shutil.copytree(SUPPORT_BOT, tmp_path / "support_bot")
    (project / "support_bot" / "broken.py").write_text("def oops(:\n    pass\n")
    graph = facts_of(project)
    assert [(w.code, w.file, w.line) for w in graph.warnings] == [("syntax_error", "support_bot/broken.py", 1)]
    assert len(graph.external_calls) == 3


def test_no_entry_points_falls_back_to_public_functions():
    graph = facts_of(NO_ENTRY_LIB)
    names = {f.qualname for f in graph.functions}
    assert graph.no_entry_points
    assert names == {"normalise", "slugify", "word_count", "top_words", "_strip_tags", "_tokenise"}
    roots = {r.function.rsplit(".", 1)[1] for r in graph.roots}
    assert roots == {"normalise", "slugify", "word_count", "top_words"}
    assert ("textlib.stats._tokenise", "textlib.clean.normalise", "exact") in edge_set(graph)
