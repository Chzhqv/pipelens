"""Helpers for tests that start runs."""

import json

WS_BASE = "ws://127.0.0.1:8000"  # websocket_connect would otherwise use Host "testserver"


def start_run(client, flow: dict, inputs: dict | None = None) -> str:
    response = client.post("/api/runs", json={"flow": flow, "inputs": inputs or {}})
    assert response.status_code == 201, response.text
    return response.json()["run_id"]


def read_events(client, run_id: str, after_seq: int = 0) -> list[dict]:
    """Every event from the WebSocket until the server closes it."""
    events = []
    with client.websocket_connect(f"{WS_BASE}/api/runs/{run_id}/events?after_seq={after_seq}") as ws:
        while True:
            message = ws.receive()
            if message["type"] == "websocket.close":
                return events
            events.append(json.loads(message["text"]))


def run_to_end(client, flow: dict, inputs: dict | None = None) -> list[dict]:
    return read_events(client, start_run(client, flow, inputs))


def of_type(events: list[dict], event_type: str) -> dict[str, dict]:
    """node_id -> event, for one event type."""
    return {e["node_id"]: e for e in events if e["type"] == event_type}
