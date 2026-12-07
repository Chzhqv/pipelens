"""PLAN.md section 3.6: token, Host and Origin checks on HTTP and WebSocket."""

import stat

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from starlette.testclient import WebSocketDenialResponse

from pipelens.main import create_app
from pipelens.security import TOKEN_HEADER
from tests.runs_util import WS_BASE

HEALTH = "/api/health"
EVENTS = f"{WS_BASE}/api/runs/nope/events"  # a missing run: closes with 4404 once let in


def ws_refusal_status(client, url=EVENTS, headers=None) -> int:
    with pytest.raises(WebSocketDenialResponse) as refused:
        with client.websocket_connect(url, headers=dict(headers or {})):
            pass
    return refused.value.status_code


def test_good_request_is_allowed(client):
    assert client.get(HEALTH).status_code == 200
    assert client.get(HEALTH, headers={"Host": "localhost:5173"}).status_code == 200
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        assert client.get(HEALTH, headers={"Origin": origin}).status_code == 200


def test_good_websocket_is_allowed(client):
    with client.websocket_connect(EVENTS, headers={"origin": "http://localhost:5173"}) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4404


def test_missing_token_is_401(settings):
    client = TestClient(create_app(settings), base_url="http://127.0.0.1:8000")
    assert client.get(HEALTH).status_code == 401
    assert client.post("/api/runs", json={}).status_code == 401
    assert ws_refusal_status(client) == 401


@pytest.mark.parametrize("token", ["wrong", "", "tök".encode()])
def test_wrong_token_is_401(client, token):
    assert client.get(HEALTH, headers={TOKEN_HEADER: token}).status_code == 401


def test_wrong_websocket_token_is_401(client):
    assert ws_refusal_status(client, headers={TOKEN_HEADER: "wrong"}) == 401


@pytest.mark.parametrize("host", ["evil.com", "evil.com:8000", "127.0.0.1.evil.com:8000", "127.0.0.1"])
def test_foreign_host_is_403(client, host):
    assert client.get(HEALTH, headers={"Host": host}).status_code == 403
    assert ws_refusal_status(client, headers={"host": host}) == 403


@pytest.mark.parametrize("origin", ["https://evil.com", "null", "http://localhost:9999"])
def test_foreign_origin_is_403(client, origin):
    assert client.get(HEALTH, headers={"Origin": origin}).status_code == 403
    assert ws_refusal_status(client, headers={"origin": origin}) == 403


def test_no_cors_headers(client):
    response = client.get(HEALTH, headers={"Origin": "http://localhost:5173"})
    assert not [h for h in response.headers if h.startswith("access-control-")]


def test_token_file_is_private_and_reused(settings):
    create_app(settings)
    token = settings.token_path.read_text()
    assert len(token) >= 32
    assert stat.S_IMODE(settings.token_path.stat().st_mode) == 0o600

    settings.token_path.chmod(0o644)
    create_app(settings)
    assert settings.token_path.read_text() == token
    assert stat.S_IMODE(settings.token_path.stat().st_mode) == 0o600
