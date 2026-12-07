"""M7: grouping rules, fallbacks and the map flow. The LLM is always a fake."""

import json
from types import SimpleNamespace

import pytest

from pipelens import llm as shared_llm
from pipelens.flow.schema import DEFAULT_MODEL
from pipelens.flow.validate import validate_flow
from pipelens.importer import name
from pipelens.importer.name import build_prompt, name_steps
from pipelens.importer.pipeline import import_project
from pipelens.importer.to_flow import to_flow
from tests.importer.helpers import NO_ENTRY_LIB, SUPPORT_BOT, facts_of

CLASSIFY = "fn:support_bot.classify.classify_ticket"
NORMALISE = "fn:support_bot.classify._normalise"
ROUTE = "fn:support_bot.router.route"
HANDLERS = [f"fn:support_bot.router.handle_{name}" for name in ("billing", "shipping", "other")]


def fake_llm(steps: list[dict], seen: list | None = None):
    """An LLM that always answers with these steps."""

    async def complete(messages, model):
        if seen is not None:
            seen.append((messages, model))
        return "Here you go:\n```json\n" + json.dumps({"steps": steps}) + "\n```"

    return complete


def step(title: str, *ids: str) -> dict:
    return {"title": title, "description": f"{title}.", "fact_ids": list(ids)}


async def test_bad_ids_duplicates_and_empty_steps_are_dropped():
    graph = facts_of(SUPPORT_BOT)
    llm = fake_llm(
        [
            step("Classify ticket", CLASSIFY, NORMALISE, "fn:made.up"),
            step("Again", CLASSIFY),
            step("Nothing", "fn:also.made.up"),
            {"title": "wrong shape"},
        ]
    )
    naming = await name_steps(graph, llm=llm)

    assert naming.warnings == []
    assert [s.title for s in naming.steps if s.title in ("Classify ticket", "Again", "Nothing")] == ["Classify ticket"]
    grouped = [i for s in naming.steps for i in s.fact_ids]
    assert sorted(grouped) == sorted(f.id for f in graph.functions)  # every function exactly once
    assert next(s for s in naming.steps if s.title == "Classify ticket").fact_ids == [CLASSIFY, NORMALISE]


@pytest.mark.parametrize("reply", ["not json", '{"nope": 1}', '{"steps": []}', "[1, 2]"])
async def test_unusable_reply_falls_back(reply):
    async def llm(messages, model):
        return reply

    graph = facts_of(SUPPORT_BOT)
    naming = await name_steps(graph, llm=llm)
    assert [s.fact_ids for s in naming.steps] == [[f.id] for f in graph.functions]
    assert naming.warnings[0].code == "naming"


async def test_llm_error_falls_back():
    async def llm(messages, model):
        raise TimeoutError("slow")

    naming = await name_steps(facts_of(SUPPORT_BOT), llm=llm)
    assert naming.warnings[0].message == (
        "Steps are named after their functions, because the model did not answer in time."
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ("AuthenticationError: litellm.AuthenticationError: bad key sk-or-v1-abc", "the API key was rejected"),
        ("APIError: OpenrouterException - {'code': 402}", "no credit left"),
        ("RateLimitError: slow down", "rate limit"),
        ("APIConnectionError: litellm.APIConnectionError", "could not be reached"),
        ("BadRequestError: model sk-or-v1-abc4290 is odd", "the model call failed: BadRequestError: model sk-*** is odd"),
    ],
)
def test_model_errors_are_explained_without_keys(error, expected):
    message = name.explain_model_error(shared_llm.LlmError(error))
    assert expected in message
    assert "abc" not in message


async def test_no_api_key_falls_back_without_calling_anything(monkeypatch):
    async def must_not_be_called(**kwargs):
        raise AssertionError("tried to call a model without a key")

    monkeypatch.setattr(shared_llm, "complete", must_not_be_called)
    graph = facts_of(SUPPORT_BOT)
    naming = await name_steps(graph)
    assert len(naming.steps) == len(graph.functions)
    assert "OPENROUTER_API_KEY" in naming.warnings[0].message


async def test_real_llm_call_goes_through_the_shared_wrapper(monkeypatch):
    sent = {}

    async def complete(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(text='{"steps": []}')

    monkeypatch.setattr(shared_llm, "complete", complete)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    reply = await name.default_complete([{"role": "user", "content": "hi"}], DEFAULT_MODEL)
    assert reply == '{"steps": []}'
    assert (sent["model"], sent["json_mode"]) == (DEFAULT_MODEL, True)


async def test_llm_error_from_the_wrapper_falls_back(monkeypatch):
    async def complete(**kwargs):
        raise shared_llm.LlmError("rate limited")

    monkeypatch.setattr(shared_llm, "complete", complete)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    naming = await name_steps(facts_of(SUPPORT_BOT))
    assert "rate limited" in naming.warnings[0].message


async def test_source_is_sent_only_when_asked():
    graph = facts_of(SUPPORT_BOT)
    assert "chat.completions.create(" not in build_prompt(graph)  # no code by default
    assert "client.chat.completions.create(" in build_prompt(graph, source_root=SUPPORT_BOT)
    assert "model=gpt-4o-mini" in build_prompt(graph)


async def test_import_passes_snippets_flag_and_default_model(tmp_path):
    seen: list = []
    llm = fake_llm([step("x", CLASSIFY)], seen)
    await import_project(str(SUPPORT_BOT), tmp_path, "imp_1", llm=llm)
    await import_project(str(SUPPORT_BOT), tmp_path, "imp_2", llm=llm, include_snippets=True)
    (without, model), (with_code, _) = seen
    assert model == DEFAULT_MODEL
    assert '"code"' not in without[1]["content"]
    assert '"code"' in with_code[1]["content"]


async def test_map_flow_of_support_bot():
    graph = facts_of(SUPPORT_BOT)
    llm = fake_llm([step("Classify ticket", CLASSIFY, NORMALISE), step("Route", ROUTE, *HANDLERS[:2])])
    naming = await name_steps(graph, llm=llm)
    flow = to_flow(graph, naming.steps, "imp_1")

    assert validate_flow(flow) == []
    assert (flow.meta.mode, flow.meta.origin, flow.meta.best_guess) == ("map", "import", True)
    assert all(n.type == "step" and n.source_refs for n in flow.nodes)
    assert all(e.kind == "calls" for e in flow.edges)

    by_label = {n.label: n for n in flow.nodes}
    classify = by_label["Classify ticket"]
    assert classify.settings.kind == "llm_call"
    assert classify.settings.llm_hint == {"model": "gpt-4o-mini", "temperature": "0"}
    assert "call:support_bot.classify.classify_ticket#1" in classify.settings.fact_ids
    assert [r.symbol for r in classify.source_refs] == [
        "support_bot.classify.classify_ticket",
        "support_bot.classify._normalise",
    ]
    assert by_label["main"].settings.kind == "entry"
    assert by_label["fetch_order_status"].settings.kind == "http_call"
    assert by_label["Route"].settings.kind == "function"

    # Merged edge keeps the weakest confidence; calls inside a step make no self-loop.
    edges = {(e.source, e.target): e.confidence for e in flow.edges}
    assert edges[(by_label["Route"].id, by_label["handle_other"].id)] == "unknown"
    assert all(source != target for source, target in edges)


def test_merged_edge_takes_the_weakest_confidence():
    graph = facts_of(SUPPORT_BOT)
    # Put route (unknown calls) together with handle_billing (exact call to build_reply)
    steps = [name.Step(title="a", fact_ids=[ROUTE, "fn:support_bot.main.handle_ticket"])]
    steps.append(name.Step(title="b", fact_ids=[HANDLERS[0], CLASSIFY]))
    rest = [f.id for f in graph.functions if f.id not in {i for s in steps for i in s.fact_ids}]
    steps += [name.Step(title=i, fact_ids=[i]) for i in rest]
    flow = to_flow(graph, steps, "imp_1")
    # a -> b holds an exact call (handle_ticket -> classify) and an unknown one (route -> handle_billing)
    assert [e.confidence for e in flow.edges if (e.source, e.target) == ("s_1", "s_2")] == ["unknown"]


async def test_map_flow_without_entry_points_hides_unused_private_functions(tmp_path):
    result = await import_project(str(NO_ENTRY_LIB), tmp_path, "imp_1")
    labels = {n.label for n in result.flow.nodes}
    assert labels == {"normalise", "slugify", "word_count", "top_words", "_strip_tags", "_tokenise"}
    assert {n.settings.kind for n in result.flow.nodes} == {"function"}
    assert result.graph.no_entry_points
    assert validate_flow(result.flow) == []
