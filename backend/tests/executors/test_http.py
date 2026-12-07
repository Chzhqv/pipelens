"""HTTP node, with a fake transport instead of the network."""

import json

import httpx
import pytest

from pipelens.runner.executors import http
from tests.executors.helpers import node, run_node


class FakeServer:
    def __init__(self, monkeypatch) -> None:
        self.requests: list[httpx.Request] = []
        self.replies: list = [httpx.Response(200, json={"ok": True})]  # the last one repeats
        transport = httpx.MockTransport(self.handle)
        monkeypatch.setattr(http, "make_client", lambda: httpx.AsyncClient(transport=transport))
        monkeypatch.setattr(http, "RETRY_DELAY_S", 0)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def server(monkeypatch) -> FakeServer:
    return FakeServer(monkeypatch)


def http_node(inputs=("city",), **settings) -> dict:
    settings = {"url": "https://example.test/{{ city }}", **settings}
    return node("http", settings, list(inputs), [("body", "json"), ("status", "json")])


def test_templated_request_and_json_body(client, server):
    tested = http_node(
        inputs=["city", "token"],
        method="POST",
        headers={"Authorization": "Bearer {{ token }}"},
        body='{"name": "{{ city }}"}',
    )
    result = run_node(client, tested, {"city": "Oslo", "token": "abc"})

    assert result.outputs == {"body": {"ok": True}, "status": 200}
    [request] = server.requests
    assert request.method == "POST" and str(request.url) == "https://example.test/Oslo"
    assert request.headers["authorization"] == "Bearer abc"
    assert request.headers["content-type"] == "application/json"
    assert json.loads(request.content) == {"name": "Oslo"}


def test_text_body_and_404_are_normal_results(client, server):
    server.replies = [httpx.Response(404, text="not here")]
    result = run_node(client, http_node(), {"city": "x"})
    assert result.outputs == {"body": "not here", "status": 404}
    assert len(server.requests) == 1


@pytest.mark.parametrize("first", [httpx.Response(503), httpx.Response(429), httpx.ConnectError("refused")])
def test_retries_then_succeeds(client, server, first):
    server.replies = [first, httpx.Response(200, json=[1])]
    result = run_node(client, http_node(retries=1), {"city": "x"})
    assert result.outputs["body"] == [1]
    assert len(server.requests) == 2 and "retrying" in result.logs[0]


@pytest.mark.parametrize(
    ("reply", "kind"),
    [(httpx.Response(500, text="oops"), "http"), (httpx.ConnectError("no"), "http"), (httpx.ReadTimeout("slow"), "timeout")],
)
def test_fails_after_the_retries(client, server, reply, kind):
    server.replies = [reply]
    result = run_node(client, http_node(retries=2), {"city": "x"})
    assert result.error["kind"] == kind and result.status == "failed"
    assert len(server.requests) == 3


def test_a_url_without_a_scheme_fails(client):
    result = run_node(client, http_node(url="{{ city }}", retries=3), {"city": "nowhere"})
    assert result.error["kind"] == "http" and result.logs == []
