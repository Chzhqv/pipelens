"""Shared bits for the recorder tests."""

import os
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SUPPORT_BOT = REPO_ROOT / "samples" / "support_bot"
FIXTURE_PROJECT = Path(__file__).with_name("fixture_project")
SUPPORT_BOT_COMMAND = "python ../support_bot_offline/run.py Where is my order 1234?"
CONFIRM = {"confirm_runs_code": True}


def import_folder(client, folder: Path) -> str:
    response = client.post("/api/imports", json={"path": str(folder)})
    assert response.status_code == 202, response.text
    import_id = response.json()["import_id"]
    assert client.get(f"/api/imports/{import_id}").json()["status"] == "done"
    return import_id


def start(client, import_id: str, command: str, **body) -> dict:
    response = client.post(f"/api/imports/{import_id}/recordings", json={"command": command, **CONFIRM, **body})
    assert response.status_code == 201, response.text
    return response.json()


def wait_until_ended(client, import_id: str, recording_id: str, timeout_s: float = 30) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        got = client.get(f"/api/imports/{import_id}/recordings/{recording_id}").json()
        if got["status"] != "running":
            return client.get(f"/api/imports/{import_id}/recordings/{recording_id}", params={"events": 1}).json()
        time.sleep(0.05)
    raise AssertionError("the recording did not end")


def record(client, import_id: str, command: str, **body) -> dict:
    return wait_until_ended(client, import_id, start(client, import_id, command, **body)["id"])


def is_alive(pid: int) -> bool:
    """True while the process exists and is not a zombie."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except OSError:
        return False
    return state != "Z"


def wait_dead(pid: int, timeout_s: float = 5) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not is_alive(pid):
            return True
        time.sleep(0.05)
    return False


def wait_for_file(path: Path, timeout_s: float = 10) -> str:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if path.exists() and path.read_text():
            return path.read_text()
        time.sleep(0.05)
    raise AssertionError(f"{path} was not written")


def calls(recording: dict, thread: int | None = 0) -> list[str]:
    return [e["name"] for e in recording["events"] if e["kind"] == "call" and (thread is None or e["thread"] == thread)]
