"""Retriever node and the sample pipelines end to end (model and network faked)."""

import json

import httpx
import litellm
import pytest

from pipelens.runner.executors import http
from tests.conftest import REPO_ROOT, load_sample
from tests.executors.helpers import node, run_node
from tests.runs_util import of_type, run_to_end

FAQ = json.loads((REPO_ROOT / "samples" / "collections" / "faq.json").read_text())


@pytest.fixture
def faq(client):
    assert client.put("/api/collections/faq", json=FAQ).json() == {"name": "faq", "count": len(FAQ["documents"])}


def retriever_node(top_k: int = 2, collection: str = "faq") -> dict:
    settings = {"collection": collection, "top_k": top_k}
    return node("retriever", settings, [("query", "text")], [("documents", "documents")])


def test_finds_the_relevant_document(client, faq):
    documents = run_node(client, retriever_node(), {"query": "How do I get a refund?"}).outputs["documents"]
    assert len(documents) == 2
    assert documents[0]["id"] == "refunds" and documents[0]["score"] > documents[1]["score"]
    assert set(documents[0]) == {"id", "text", "score", "meta"}


def test_no_shared_words_gives_no_documents(client, faq):
    assert run_node(client, retriever_node(), {"query": "zebra"}).outputs["documents"] == []


def test_unknown_collection(client):
    result = run_node(client, retriever_node(collection="nope"), {"query": "x"})
    assert "PUT /api/collections/nope" in result.error["message"]


def test_one_document_collection(client):
    client.put("/api/collections/one", json={"documents": [{"id": "1", "text": "only apples"}]})
    result = run_node(client, retriever_node(collection="one"), {"query": "apples"})
    assert [d["id"] for d in result.outputs["documents"]] == ["1"]


@pytest.mark.parametrize(("confident", "output", "skipped"), [(True, "answer", "out_unsure"), (False, "unsure", "out_ok")])
def test_rag_sample(client, faq, monkeypatch, confident, output, skipped):
    real = litellm.acompletion
    reply = {"answer": "From the Orders page.", "confident": confident}

    async def fake(**params):
        assert "refund within 30 days" in params["messages"][-1]["content"]
        return await real(**params, mock_response=json.dumps(reply))

    monkeypatch.setattr(litellm, "acompletion", fake)
    events = run_to_end(client, load_sample("rag_with_condition.json"))

    assert events[-1]["status"] == "succeeded"
    assert events[-1]["outputs"] == {output: reply}
    assert set(of_type(events, "node_skipped")) == {skipped}


def test_http_code_sample(client, monkeypatch):
    weather = {"current_condition": [{"weatherDesc": [{"value": "Sunny"}], "temp_C": "21"}]}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=weather))
    monkeypatch.setattr(http, "make_client", lambda: httpx.AsyncClient(transport=transport))

    events = run_to_end(client, load_sample("http_code.json"))
    assert events[-1]["outputs"] == {"summary": "Sunny, 21 C"}
