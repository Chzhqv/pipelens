"""Broken flows: each mutation of a good sample must give the expected error."""

import copy

import pytest
from pydantic import ValidationError

from pipelens.flow.migrate import load_flow
from pipelens.flow.validate import port_compatible, template_variables, validate_flow
from tests.conftest import load_sample


def qa() -> dict:
    return copy.deepcopy(load_sample("qa_simple.json"))


def a_map() -> dict:
    return copy.deepcopy(load_sample("map_support_bot.json"))


def node(flow: dict, node_id: str) -> dict:
    return next(n for n in flow["nodes"] if n["id"] == node_id)


def codes(data: dict) -> set[str]:
    return {e.code for e in validate_flow(load_flow(data))}


# ---------------------------------------------------------------- pipelines


def test_cycle():
    f = qa()
    code = lambda nid, x: {  # noqa: E731
        "id": nid, "type": "code", "label": nid, "position": {"x": 0, "y": 0},
        "inputs": [{"name": "x", "type": "any"}], "outputs": [{"name": "y", "type": "any"}],
        "settings": {"mode": "inline", "code": "outputs = {'y': x}"},
    }
    f["nodes"] += [code("a", 1), code("b", 2)]
    f["edges"] += [
        {"id": "ab", "source": "a", "sourceHandle": "y", "target": "b", "targetHandle": "x"},
        {"id": "ba", "source": "b", "sourceHandle": "y", "target": "a", "targetHandle": "x"},
    ]
    errors = validate_flow(load_flow(f))
    assert {e.node_id for e in errors if e.code == "cycle"} == {"a", "b"}


def test_bad_port_type():
    f = qa()
    node(f, "in")["settings"]["fields"][0]["type"] = "bool"
    node(f, "in")["outputs"][0]["type"] = "bool"
    errors = validate_flow(load_flow(f))
    assert [(e.code, e.edge_id) for e in errors] == [("port_type", "e1")]


def test_missing_edge():
    f = qa()
    f["edges"] = [e for e in f["edges"] if e["id"] != "e2"]
    errors = validate_flow(load_flow(f))
    assert [(e.code, e.node_id, e.port) for e in errors] == [("input_missing", "llm1", "prompt")]


def test_input_taken_twice():
    f = qa()
    f["edges"].append({"id": "e9", "source": "in", "sourceHandle": "question", "target": "out", "targetHandle": "answer"})
    assert codes(f) == {"input_taken"}


def test_unknown_node_and_port():
    f = qa()
    f["edges"].append({"id": "e9", "source": "ghost", "sourceHandle": "x", "target": "out", "targetHandle": "answer"})
    f["edges"].append({"id": "e10", "source": "in", "sourceHandle": "nope", "target": "p1", "targetHandle": "question"})
    assert {"unknown_node", "unknown_port"} <= codes(f)


def test_calls_edge_in_pipeline():
    f = qa()
    f["edges"].append({"id": "c1", "kind": "calls", "source": "in", "target": "out"})
    assert codes(f) == {"bad_edge_kind"}


def test_step_node_in_pipeline():
    f = qa()
    f["nodes"].append(a_map()["nodes"][0])
    assert codes(f) == {"bad_node_type"}


def test_prompt_ports_must_match_template():
    f = qa()
    node(f, "p1")["settings"]["template"] = "{{ question }} in a {{ tone }} tone"
    errors = validate_flow(load_flow(f))
    assert [(e.code, e.node_id) for e in errors] == [("ports_mismatch", "p1")]
    assert "tone" in errors[0].message


def test_prompt_bad_template():
    f = qa()
    node(f, "p1")["settings"]["template"] = "{{ question "
    assert codes(f) == {"bad_template"}


def test_no_output_node():
    f = qa()
    f["nodes"] = [n for n in f["nodes"] if n["id"] != "out"]
    f["edges"] = [e for e in f["edges"] if e["target"] != "out"]
    assert codes(f) == {"missing_output_node"}


def test_duplicate_node_id():
    f = qa()
    f["nodes"].append(copy.deepcopy(node(f, "out")))
    assert "duplicate_id" in codes(f)


def test_empty_inline_code():
    f = load_sample("http_code.json")
    node(f, "code")["settings"]["code"] = "   "
    assert codes(f) == {"bad_settings"}


# ---------------------------------------------------------------- maps


def test_llm_node_in_map():
    m = a_map()
    m["nodes"].append(node(qa(), "llm1"))
    assert codes(m) == {"bad_node_type"}


def test_data_edge_in_map():
    m = a_map()
    m["edges"][0]["kind"] = "data"
    assert codes(m) == {"bad_edge_kind"}


def test_map_allows_cycles():
    m = a_map()
    m["edges"].append({"id": "c9", "kind": "calls", "source": "s_answer", "target": "s_main"})
    assert codes(m) == set()


# ---------------------------------------------------------------- shape errors (Pydantic)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda f: f["nodes"][0].update(type="teleport"),  # unknown node type
        lambda f: f["nodes"][0].update(colour="red"),  # unknown field
        lambda f: f["edges"][0].update(kind="maybe"),  # bad edge kind
        lambda f: f.update(id="has space"),  # bad id
        lambda f: node(f, "llm1")["settings"].update(temperature=5),  # out of range
    ],
)
def test_shape_errors(mutate):
    f = qa()
    mutate(f)
    with pytest.raises(ValidationError):
        load_flow(f)


def test_validate_endpoint_reports_errors(client):
    f = qa()
    f["edges"] = []
    body = client.post("/api/flows/validate", json=f).json()
    assert body["ok"] is False
    assert {e["code"] for e in body["errors"]} == {"input_missing"}

    f["nodes"][0]["type"] = "teleport"
    body = client.post("/api/flows/validate", json=f).json()
    assert body["ok"] is False and body["errors"]


# ---------------------------------------------------------------- helpers


def test_port_compat_table():
    assert port_compatible("documents", "json")
    assert port_compatible("any", "bool")
    assert port_compatible("text", "any")
    assert not port_compatible("json", "text")
    assert not port_compatible("bool", "text")


def test_template_variables_ignores_loop_vars():
    assert template_variables("{% for d in docs %}{{ d.text }}{% endfor %}{{ q }}") == {"docs", "q"}
