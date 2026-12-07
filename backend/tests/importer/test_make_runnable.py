"""M8: 'Make runnable' turns chosen map steps into a pipeline."""

import pytest

from pipelens import llm
from pipelens.flow.schema import DEFAULT_MODEL, Flow
from pipelens.flow.validate import validate_flow
from pipelens.importer.make_runnable import UnknownSteps, make_runnable
from pipelens.importer.name import Step
from pipelens.importer.to_flow import to_flow
from tests.importer.helpers import NO_ENTRY_LIB, SUPPORT_BOT, facts_of, write_project
from tests.runs_util import run_to_end


def build(graph, steps: list[Step] | None = None):
    """The map of `graph`, by default with one step per function."""
    steps = steps or [Step(title=f.qualname, fact_ids=[f.id]) for f in graph.functions]
    return to_flow(graph, steps, "imp_1")


def ids(map_flow: Flow, *labels: str) -> list[str]:
    by_label = {n.label: n.id for n in map_flow.nodes}
    return [by_label[label] for label in labels]


def only_unwired(flow: Flow) -> bool:
    """The only complaints a fresh pipeline may have."""
    Flow.model_validate_json(flow.model_dump_json())  # it loads
    return {e.code for e in validate_flow(flow)} <= {"input_missing"}


def one(flow: Flow, node_type: str):
    (node,) = [n for n in flow.nodes if n.type == node_type]
    return node


def test_llm_steps_become_prompt_and_llm_pairs():
    graph = facts_of(SUPPORT_BOT)
    the_map = build(graph)
    flow = make_runnable(the_map, graph, ids(the_map, "build_reply", "classify_ticket"))

    # Map order (left to right), not the order the ids were given in.
    assert [n.type for n in flow.nodes] == ["input", "prompt", "llm", "prompt", "llm", "output"]
    assert [n.label for n in flow.nodes if n.type == "llm"] == ["classify_ticket", "build_reply"]
    assert only_unwired(flow)
    assert (flow.meta.mode, flow.meta.origin, flow.meta.import_id) == ("pipeline", "import", "imp_1")
    assert flow.id != the_map.id

    # The only edges are prompt -> llm inside each pair.
    assert [(e.kind, e.sourceHandle, e.targetHandle) for e in flow.edges] == [("data", "prompt", "prompt")] * 2

    classify_prompt, classify_llm, reply_prompt, reply_llm = flow.nodes[1:5]
    assert classify_llm.settings.model == DEFAULT_MODEL  # never the provider's own name
    assert "The code used gpt-4o-mini; change the model here" in classify_llm.notes
    assert classify_llm.settings.temperature == 0
    assert classify_prompt.settings.template == "{{ text }}"  # no literal prompt: the parameter
    assert [p.name for p in classify_prompt.inputs] == ["text"]
    assert reply_llm.settings.model == DEFAULT_MODEL
    assert "The code used claude-haiku-5-5;" in reply_llm.notes
    assert reply_llm.settings.max_tokens == 300
    assert reply_prompt.settings.system == "You are a friendly support agent. Use only the facts given."
    assert [p.name for p in reply_prompt.inputs] == ["question", "context"]
    for node in (reply_prompt, reply_llm):
        assert [r.symbol for r in node.source_refs] == ["support_bot.answer.build_reply"]


def test_http_and_function_steps():
    graph = facts_of(SUPPORT_BOT)
    the_map = build(graph)
    flow = make_runnable(the_map, graph, ids(the_map, "fetch_order_status", "search", "main"))
    assert only_unwired(flow)
    assert flow.edges == []

    http = one(flow, "http")
    assert (http.settings.method, http.settings.url) == ("GET", "{{ url }}")  # URL is built at run time
    assert [p.name for p in http.inputs] == ["url"]

    codes = {n.label: n for n in flow.nodes if n.type == "code"}
    search = codes["search"]
    assert search.settings.mode == "function"
    assert search.settings.env == []  # imported code gets no server variables by default
    function = search.settings.function
    assert (function.import_id, function.module, function.qualname) == ("imp_1", "support_bot.retrieve", "search")
    assert [(p.name, p.required) for p in search.inputs] == [("question", True), ("top_k", False)]
    assert [(p.name, p.type) for p in search.outputs] == [("result", "any")]
    assert codes["main"].inputs == []


def test_grouped_step_calls_the_first_function_from_the_entry():
    graph = facts_of(SUPPORT_BOT)
    group = ["fn:support_bot.retrieve.load_faq", "fn:support_bot.retrieve.search"]  # load_faq comes first in the file
    rest = [Step(title=f.id, fact_ids=[f.id]) for f in graph.functions if f.id not in group]
    the_map = build(graph, [Step(title="Look up the FAQ", fact_ids=group), *rest])
    flow = make_runnable(the_map, graph, ids(the_map, "Look up the FAQ"))

    code = one(flow, "code")
    assert code.settings.function.qualname == "search"  # search calls load_faq
    assert "search, load_faq" in code.notes
    assert len(code.source_refs) == 2


def test_literal_prompt_url_and_awkward_text(tmp_path):
    source = '''
import requests
from openai import OpenAI

SYSTEM = "Answer with {{ braces }}"

def ask():
    OpenAI().chat.completions.create(
        model="openrouter/x/y",
        temperature=9,
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": "Say hi {% if %}"}],
    )

def send():
    requests.options("https://example.com/x")

def embed(text):
    OpenAI().embeddings.create(model="text-embedding-3-small", input=text)

def main():
    ask()
    send()
    embed("a")
'''
    graph = facts_of(write_project(tmp_path, {"app.py": source}))
    the_map = build(graph)
    flow = make_runnable(the_map, graph, ids(the_map, "ask", "send", "embed"))
    assert only_unwired(flow)  # braces in literal text must not turn into variables

    nodes = {f"{n.type}:{n.label.removesuffix(' (prompt)')}": n for n in flow.nodes}
    prompt = nodes["prompt:ask"]
    assert prompt.inputs == []
    assert prompt.settings.template == "{% raw %}Say hi {% if %}{% endraw %}"
    assert prompt.settings.system == "{% raw %}Answer with {{ braces }}{% endraw %}"
    assert nodes["llm:ask"].settings.model == DEFAULT_MODEL
    assert "The code used openrouter/x/y;" in nodes["llm:ask"].notes
    assert nodes["llm:ask"].settings.temperature == 0.2  # 9 is out of range
    assert nodes["http:send"].settings.url == "https://example.com/x"
    assert nodes["http:send"].settings.method == "GET"
    assert "OPTIONS" in nodes["http:send"].notes
    assert nodes["llm:embed"].settings.model == DEFAULT_MODEL
    assert "embeddings" in nodes["llm:embed"].notes
    assert "The code used" not in nodes["llm:embed"].notes  # an llm node cannot run that model


def test_methods_and_star_arguments(tmp_path):
    source = """
class Bot:
    def reply(self, question, *rest, tone="kind", **extra): pass

def main():
    Bot().reply("x")
"""
    graph = facts_of(write_project(tmp_path, {"app.py": source}))
    the_map = build(graph)
    code = one(make_runnable(the_map, graph, ids(the_map, "Bot.reply")), "code")
    assert [(p.name, p.required) for p in code.inputs] == [("question", True), ("tone", False)]
    assert code.settings.function.qualname == "Bot.reply"
    assert "*rest, **extra" in code.notes


def test_grouped_llm_step_says_which_code_is_left_out():
    graph = facts_of(SUPPORT_BOT)
    group = ["fn:support_bot.answer.build_reply", "fn:support_bot.retrieve.search"]
    rest = [Step(title=f.id, fact_ids=[f.id]) for f in graph.functions if f.id not in group]
    the_map = build(graph, [Step(title="Answer", fact_ids=group), *rest])
    llm_node = one(make_runnable(the_map, graph, ids(the_map, "Answer")), "llm")
    assert "build_reply, search" in llm_node.notes
    assert "not run here" in llm_node.notes


@pytest.mark.parametrize("step_ids", [[], ["s_999"], ["s_1", "nope"]])
def test_unknown_or_empty_step_ids(step_ids):
    graph = facts_of(NO_ENTRY_LIB)
    with pytest.raises(UnknownSteps):
        make_runnable(build(graph), graph, step_ids)


# ---------------------------------------------------------------------------- through the API


def import_folder(client, folder) -> dict:
    response = client.post("/api/imports", json={"path": str(folder)})
    assert response.status_code == 202
    return client.get(f"/api/imports/{response.json()['import_id']}").json()


def test_finished_map_is_saved_as_a_flow(client):
    done = import_folder(client, SUPPORT_BOT)
    map_id = f"map_{done['id']}"
    assert {"id": map_id, "mode": "map"}.items() <= client.get("/api/flows").json()[0].items()
    assert client.get(f"/api/flows/{map_id}").json() == done["flow"]


def test_make_runnable_saves_a_new_flow_and_leaves_the_map(client):
    done = import_folder(client, SUPPORT_BOT)
    step = next(n["id"] for n in done["flow"]["nodes"] if n["label"] == "classify_ticket")
    url = f"/api/imports/{done['id']}/make-runnable"

    response = client.post(url, json={"step_ids": [step]})
    assert response.status_code == 201, response.text
    made = response.json()
    assert client.get(f"/api/flows/{made['id']}").json() == made
    assert client.get(f"/api/flows/map_{done['id']}").json() == done["flow"]
    assert client.post(url, json={"step_ids": [step]}).json()["id"] != made["id"]  # always a new flow

    for bad in ({"step_ids": []}, {"step_ids": ["s_999"]}, {}, {"step_ids": [step], "x": 1}):
        assert client.post(url, json=bad).status_code == 422, bad
    assert client.post("/api/imports/imp_nope/make-runnable", json={"step_ids": [step]}).status_code == 404


def test_make_runnable_needs_a_finished_import(client, tmp_path):
    (tmp_path / "empty").mkdir()
    failed = import_folder(client, tmp_path / "empty")
    response = client.post(f"/api/imports/{failed['id']}/make-runnable", json={"step_ids": ["s_1"]})
    assert response.status_code == 409


def test_made_flow_runs_after_wiring(client):
    """The whole path: import, make runnable, connect two edges, run the real function."""
    done = import_folder(client, NO_ENTRY_LIB)
    step = next(n["id"] for n in done["flow"]["nodes"] if n["label"] == "slugify")
    flow = client.post(f"/api/imports/{done['id']}/make-runnable", json={"step_ids": [step]}).json()
    code = next(n for n in flow["nodes"] if n["type"] == "code")
    flow["edges"] += [
        {"id": "w1", "source": "input", "sourceHandle": "input", "target": code["id"], "targetHandle": "text"},
        {"id": "w2", "source": code["id"], "sourceHandle": "result", "target": "output", "targetHandle": "result"},
    ]
    assert client.post("/api/flows/validate", json=flow).json() == {"ok": True, "errors": []}

    finished = run_to_end(client, flow, {"input": "<b>Hello</b>  World"})[-1]
    assert (finished["status"], finished["outputs"]) == ("succeeded", {"result": "hello-world"}), finished


def wire(source: str, source_port: str, target: str, target_port: str) -> dict:
    edge_id = f"w_{source}_{target}_{target_port}"
    return {"id": edge_id, "source": source, "sourceHandle": source_port, "target": target, "targetHandle": target_port}


def test_made_llm_pairs_run_after_wiring(client, monkeypatch):
    """classify -> answer, wired by hand, with a fake model behind the llm nodes."""
    sent = []

    async def complete(*, model, messages, **kwargs):
        sent.append((model, messages))
        return llm.LlmResult(f"reply {len(sent)}", model, "stop", 1, 1, 2, 0.0)

    done = import_folder(client, SUPPORT_BOT)  # no key, so naming falls back
    monkeypatch.setattr(llm, "complete", complete)
    labels = {n["label"]: n["id"] for n in done["flow"]["nodes"]}
    chosen = [labels["classify_ticket"], labels["build_reply"]]
    flow = client.post(f"/api/imports/{done['id']}/make-runnable", json={"step_ids": chosen}).json()

    classify, reply = labels["classify_ticket"], labels["build_reply"]
    flow["edges"] += [
        wire("input", "input", f"{classify}_prompt", "text"),
        wire("input", "input", f"{reply}_prompt", "question"),
        wire(f"{classify}_llm", "text", f"{reply}_prompt", "context"),
        wire(f"{reply}_llm", "text", "output", "result"),
    ]
    finished = run_to_end(client, flow, {"input": "Where is my order?"})[-1]

    assert (finished["status"], finished["outputs"]) == ("succeeded", {"result": "reply 2"}), finished
    assert [model for model, _ in sent] == [DEFAULT_MODEL, DEFAULT_MODEL]
    assert sent[0][1] == [{"role": "user", "content": "Where is my order?"}]
    assert sent[1][1][0]["role"] == "system"
    assert sent[1][1][1]["content"] == "Where is my order?\n\nreply 1"


def test_unconnected_optional_port_uses_the_function_default(client):
    done = import_folder(client, SUPPORT_BOT)
    step = next(n["id"] for n in done["flow"]["nodes"] if n["label"] == "search")
    flow = client.post(f"/api/imports/{done['id']}/make-runnable", json={"step_ids": [step]}).json()
    flow["edges"] += [  # `top_k` stays unconnected
        wire("input", "input", f"{step}_code", "question"),
        wire(f"{step}_code", "result", "output", "result"),
    ]
    finished = run_to_end(client, flow, {"input": "Where is my order?"})[-1]
    assert finished["status"] == "succeeded", finished
    assert len(finished["outputs"]["result"]) == 2  # search()'s default top_k
