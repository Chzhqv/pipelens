"""POST/GET /api/runs and the event WebSocket with replay."""

import time

import pytest
from starlette.websockets import WebSocketDisconnect

from pipelens.runner.events import RunEventMessage
from tests.runner.stubs import chain
from tests.runs_util import WS_BASE, read_events, run_to_end, start_run


def test_get_run_returns_the_ordered_events(client, stubs):
    events = run_to_end(client, chain())
    run = client.get(f"/api/runs/{events[0]['run_id']}").json()

    assert run["flow_id"] == "flow_test" and run["status"] == "succeeded"
    assert run["events"] == events
    for event in events:
        RunEventMessage.model_validate(event)


def test_replay_after_seq(client, stubs):
    events = run_to_end(client, chain())
    run_id = events[0]["run_id"]
    assert read_events(client, run_id, after_seq=4) == events[4:]
    assert read_events(client, run_id, after_seq=len(events)) == []


def test_reconnect_during_a_run_gets_every_event_once(client, stubs):
    run_id = start_run(client, chain("sleep 0.3"))
    with client.websocket_connect(f"{WS_BASE}/api/runs/{run_id}/events") as ws:
        first = [ws.receive_json(), ws.receive_json()]
    rest = read_events(client, run_id, after_seq=first[-1]["seq"])

    events = first + rest
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert events[-1]["type"] == "run_finished"


def test_a_closed_socket_stops_listening_during_a_quiet_node(client, stubs):
    run_id = start_run(client, chain("sleep 30"))
    with client.websocket_connect(f"{WS_BASE}/api/runs/{run_id}/events") as ws:
        while ws.receive_json()["type"] != "node_log":
            pass
    recorder = client.app.state.runs.active[run_id].flow_run.recorder
    end = time.monotonic() + 2
    while recorder._listeners and time.monotonic() < end:
        time.sleep(0.01)
    assert not recorder._listeners
    client.post(f"/api/runs/{run_id}/cancel")


def test_run_by_flow_id_uses_a_snapshot(client, stubs):
    client.post("/api/flows", json=chain())
    response = client.post("/api/runs", json={"flow_id": "flow_test", "inputs": {"x": "saved"}})
    run_id = response.json()["run_id"]
    client.delete("/api/flows/flow_test")

    assert read_events(client, run_id)[-1]["outputs"] == {"r": "saved"}
    assert client.app.state.store.get_run_snapshot(run_id)["id"] == "flow_test"


def test_a_bare_flow_body_works(client, stubs):
    response = client.post("/api/runs", json=chain())
    assert response.status_code == 201


def test_run_request_needs_exactly_one_flow(client):
    assert client.post("/api/runs", json={"inputs": {}}).status_code == 422
    assert client.post("/api/runs", json={"flow_id": "a", "flow": chain()}).status_code == 422
    assert client.post("/api/runs", json={"flow_id": "nope"}).status_code == 404


def test_unknown_run(client):
    assert client.get("/api/runs/nope").status_code == 404
    assert client.post("/api/runs/nope/cancel").status_code == 404
    with client.websocket_connect(f"{WS_BASE}/api/runs/nope/events") as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4404


def test_long_values_are_cut_in_previews_only(client, stubs):
    events = run_to_end(client, chain(), {"x": "y" * 5000})
    preview = next(e for e in events if e["type"] == "node_finished")["outputs_preview"]
    assert len(preview["x"]) == 2001
    assert len(events[-1]["outputs"]["r"]) == 5000
