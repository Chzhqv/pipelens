"""Every file in samples/flows/ must load and pass validation."""

import pytest

from pipelens.flow.migrate import load_flow
from pipelens.flow.validate import validate_flow
from tests.conftest import SAMPLE_FLOWS, load_sample

SAMPLES = sorted(p.name for p in SAMPLE_FLOWS.glob("*.json"))


def test_there_are_samples():
    assert {"qa_simple.json", "rag_with_condition.json", "http_code.json", "map_support_bot.json"} <= set(SAMPLES)


@pytest.mark.parametrize("name", SAMPLES)
def test_sample_is_valid(name):
    flow = load_flow(load_sample(name))
    assert validate_flow(flow) == []


@pytest.mark.parametrize("name", SAMPLES)
def test_sample_round_trips(name):
    """Dump → load gives the same flow (nothing lost or invented)."""
    flow = load_flow(load_sample(name))
    again = load_flow(flow.model_dump(mode="json"))
    assert again == flow


def test_map_sample_is_a_map():
    flow = load_flow(load_sample("map_support_bot.json"))
    assert flow.meta.mode == "map"
    assert all(e.kind == "calls" for e in flow.edges)
    assert all(n.type == "step" and n.source_refs for n in flow.nodes)


def test_validate_endpoint_accepts_sample(client):
    r = client.post("/api/flows/validate", json=load_sample("qa_simple.json"))
    assert r.status_code == 200
    assert r.json() == {"ok": True, "errors": []}
