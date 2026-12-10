"""The /recordings routes: confirmation, checks, stop, list, delete, restart and shutdown."""

import time

import pytest
from fastapi.testclient import TestClient

from pipelens.main import create_app
from pipelens.recording.format import Recording
from pipelens.recording.store import RecordingStore
from pipelens.security import TOKEN_HEADER
from tests.recording.helpers import (
    CONFIRM,
    FIXTURE_PROJECT,
    SUPPORT_BOT,
    SUPPORT_BOT_COMMAND,
    import_folder,
    record,
    start,
    wait_dead,
    wait_for_file,
    wait_until_ended,
)


@pytest.fixture
def fixture_import(client):
    return import_folder(client, FIXTURE_PROJECT)


def url(import_id, *rest):
    return "/".join([f"/api/imports/{import_id}/recordings", *rest])


@pytest.mark.parametrize(
    "body",
    [
        {"command": "python loop.py loop 3"},  # no confirmation
        {"command": "python loop.py loop 3", "confirm_runs_code": False},
        {"command": "", **CONFIRM},
        {"command": "   ", **CONFIRM},
        {"command": "python 'unclosed", **CONFIRM},
        {"command": "python loop.py loop 3", "timeout_s": 4, **CONFIRM},
        {"command": "python loop.py loop 3", "timeout_s": 601, **CONFIRM},
        {"command": "python loop.py loop 3", "env_names": ["NOT A NAME"], **CONFIRM},
        {"command": "python loop.py loop 3", "env_names": ["PIPELENS_REC_DIR"], **CONFIRM},
        {"command": "python loop.py loop 3", "surprise": 1, **CONFIRM},
    ],
)
def test_bad_requests_are_refused_and_nothing_runs(client, fixture_import, body):
    response = client.post(url(fixture_import), json=body)
    assert response.status_code == 422, response.text
    assert client.get(url(fixture_import)).json() == []


def test_without_confirmation_the_message_says_why(client, fixture_import):
    response = client.post(url(fixture_import), json={"command": "python loop.py loop 3"})
    assert "confirm_runs_code" in response.json()["detail"]


def test_unknown_or_unfinished_import(client, settings):
    assert client.post(url("imp_nope"), json={"command": "python x.py", **CONFIRM}).status_code == 404
    from pipelens.importer.repo import ImportRecord, ImportRepo

    ImportRepo(settings.db_path).create(ImportRecord(id="imp_failed", status="failed", source="s", project_root="/tmp"))
    response = client.post(url("imp_failed"), json={"command": "python x.py", **CONFIRM})
    assert response.status_code == 409


def test_a_recording_through_the_api(client, fixture_import):
    started = start(client, fixture_import, "python loop.py loop 5")
    assert started["status"] == "running" and started["events"] == []
    assert started["id"].startswith("rec_") and len(started["id"]) == 16
    assert (started["command"], started["previews"], started["env_names"]) == ("python loop.py loop 5", False, [])
    done = wait_until_ended(client, fixture_import, started["id"])
    assert done["status"] == "finished" and done["event_count"] == len(done["events"]) == 10
    tick = next(e for e in done["events"] if e["name"] == "tick")
    assert (tick["repeats"], tick["function"]) == (5, "fn:work.tick")
    assert (done["events"][0]["name"], done["events"][0].get("function")) == ("<module>", None)  # not in the map
    without = client.get(url(fixture_import, started["id"])).json()
    assert without["events"] == [] and without["event_count"] == 10


def test_one_at_a_time_per_import_and_stop_keeps_the_events(client, fixture_import, tmp_path, monkeypatch):
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    running = start(client, fixture_import, "python sleeper.py", env_names=["REC_TEST_PIDFILE"])
    second = client.post(url(fixture_import), json={"command": "python loop.py loop 1", **CONFIRM})
    assert second.status_code == 409 and "already running" in second.json()["detail"]
    pid = int(wait_for_file(tmp_path / "pid"))
    time.sleep(0.3)
    assert client.delete(url(fixture_import, running["id"])).status_code == 409
    assert client.get(url(fixture_import, running["id"], "tour")).status_code == 409
    stopped = client.post(url(fixture_import, running["id"], "stop")).json()
    assert stopped["status"] == "stopped" and stopped["event_count"] >= 4
    assert wait_dead(pid)
    again = client.post(url(fixture_import, running["id"], "stop"))  # already ended: returned as it is
    assert again.status_code == 200 and again.json()["status"] == "stopped"
    assert client.post(url(fixture_import), json={"command": "python loop.py loop 1", **CONFIRM}).status_code == 201


def test_at_most_two_in_the_server(client, tmp_path, monkeypatch):
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    imports = [import_folder(client, FIXTURE_PROJECT) for _ in range(3)]
    ids = [start(client, i, "python sleeper.py")["id"] for i in imports[:2]]
    third = client.post(url(imports[2]), json={"command": "python loop.py loop 1", **CONFIRM})
    assert third.status_code == 409
    for import_id, recording_id in zip(imports, ids):
        client.post(url(import_id, recording_id, "stop"))


def test_list_newest_first_and_delete_removes_row_and_file(client, fixture_import, settings):
    first = record(client, fixture_import, "python loop.py loop 1")
    second = record(client, fixture_import, "python loop.py loop 2")
    listed = client.get(url(fixture_import)).json()
    assert [r["id"] for r in listed] == [second["id"], first["id"]]
    assert all(r["events"] == [] for r in listed)
    path = settings.recordings_dir / f"{first['id']}.json"
    assert path.is_file()
    assert client.delete(url(fixture_import, first["id"])).status_code == 204
    assert not path.exists()
    assert client.get(url(fixture_import, first["id"])).status_code == 404
    assert [r["id"] for r in client.get(url(fixture_import)).json()] == [second["id"]]
    rows = RecordingStore(settings.db_path, settings.recordings_dir)._run("SELECT id FROM recordings")
    assert [row["id"] for row in rows] == [second["id"]]
    assert client.delete(url(fixture_import, first["id"])).status_code == 404
    assert client.get(url("imp_other", second["id"])).status_code == 404


def test_a_row_whose_file_is_gone_is_not_listed(client, fixture_import, settings):
    done = record(client, fixture_import, "python loop.py loop 1")
    (settings.recordings_dir / f"{done['id']}.json").unlink()
    assert client.get(url(fixture_import)).json() == []
    assert client.get(url(fixture_import, done["id"])).status_code == 404


def test_previews_off_leave_no_preview_in_the_stored_file(client, fixture_import, settings):
    done = record(client, fixture_import, "python values.py")
    text = (settings.recordings_dir / f"{done['id']}.json").read_text()
    assert '"preview"' not in text and "Ada" not in text and "4711" not in text
    on = record(client, fixture_import, "python values.py", previews=True)
    text = (settings.recordings_dir / f"{on['id']}.json").read_text()
    assert '"preview": "name=\'Ada' in text
    assert ("sk-" + "abcdefghijklmnop1234567890") not in text


def test_a_recording_survives_a_restart(settings, client):
    import_id = import_folder(client, SUPPORT_BOT)
    done = record(client, import_id, SUPPORT_BOT_COMMAND)
    tour = client.get(url(import_id, done["id"], "tour")).json()
    app = create_app(settings)
    token = settings.token_path.read_text()
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={TOKEN_HEADER: token}) as again:
        assert [r["id"] for r in again.get(url(import_id)).json()] == [done["id"]]
        assert again.get(url(import_id, done["id"]), params={"events": 1}).json() == done
        assert again.get(url(import_id, done["id"], "tour")).json() == tour
        assert again.delete(url(import_id, done["id"])).status_code == 204
        assert again.get(url(import_id)).json() == []


def test_recordings_running_at_startup_become_failed(request, settings):
    settings.ensure_dirs()
    store = RecordingStore(settings.db_path, settings.recordings_dir)
    stale = Recording(
        id="rec_00000000beef", import_id="imp_x", language="python", command="python x.py", env_names=[],
        previews=False, status="running", exit_code=None, started_at="2026-12-09T00:00:00.000Z",
        duration_ms=None, event_count=0, dropped=0, note=None, stderr_tail=None, events=[],
    )
    store.save(stale)
    request.getfixturevalue("client")  # starting the app runs the startup hook
    got = store.get("imp_x", "rec_00000000beef", events=True)
    assert got.status == "failed" and got.note == "The server restarted during this recording."
    assert store._run("SELECT status FROM recordings")[0]["status"] == "failed"


def test_server_shutdown_kills_a_running_recording_and_keeps_it(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    app = create_app(settings)
    token = settings.token_path.read_text()
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={TOKEN_HEADER: token}) as client:
        import_id = import_folder(client, FIXTURE_PROJECT)
        running = start(client, import_id, "python sleeper.py spawn", env_names=["REC_TEST_PIDFILE"])
        pids = [int(wait_for_file(tmp_path / "pid")), int(wait_for_file(tmp_path / "pid.child"))]
        time.sleep(0.3)
    assert all(wait_dead(pid) for pid in pids)
    stored = RecordingStore(settings.db_path, settings.recordings_dir).get(import_id, running["id"], events=True)
    assert stored.status == "stopped" and stored.note.startswith("Stopped because the server shut down")
    assert [e.name for e in stored.events if e.kind == "call"][:2] == ["<module>", "wait_forever"]
    assert not (settings.recordings_dir / f"{running['id']}.events").exists()
