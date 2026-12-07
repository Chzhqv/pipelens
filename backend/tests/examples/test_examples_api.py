"""GET /api/examples: the sample flows, and nothing else."""

import pytest

from tests.conftest import SAMPLE_FLOWS, load_sample


def test_lists_every_sample_flow(client):
    listed = client.get("/api/examples").json()
    assert [e["name"] for e in listed] == sorted(p.stem for p in SAMPLE_FLOWS.glob("*.json"))
    by_name = {e["name"]: e for e in listed}
    assert by_name["qa_simple"] == {
        "name": "qa_simple",
        "title": "Simple Q&A",
        "description": "Ask a model one question.",
        "mode": "pipeline",
    }
    assert by_name["map_support_bot"]["mode"] == "map"


def test_each_listed_example_can_be_loaded_and_is_valid(client):
    for example in client.get("/api/examples").json():
        flow = client.get(f"/api/examples/{example['name']}").json()
        assert flow["id"] == load_sample(f"{example['name']}.json")["id"]
        assert client.post("/api/flows/validate", json=flow).json() == {"ok": True, "errors": []}


@pytest.mark.parametrize(
    "name",
    ["nope", "qa_simple.json", "..%2F..%2FREADME", "%2Fetc%2Fpasswd", "..", "%2E%2E%2Fcollections%2Ffaq"],
)
def test_only_listed_names_work(client, name):
    assert client.get(f"/api/examples/{name}").status_code == 404


def test_examples_need_the_token(client):
    assert client.get("/api/examples", headers={"X-Pipelens-Token": "wrong"}).status_code == 401
