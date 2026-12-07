"""SQLite store: restart handling."""

from fastapi.testclient import TestClient

from pipelens.main import create_app
from pipelens.runner.events import RunEventMessage
from pipelens.store.db import Store


def test_stale_runs_become_failed_on_startup(settings):
    store = Store(settings.db_path)
    store.create_run("run_old", {"id": "flow_x"}, {})
    store.add_event({"run_id": "run_old", "seq": 1, "ts": 1.0, "type": "run_started", "flow_id": "flow_x"})
    store.close()

    app = create_app(settings)
    with TestClient(app):  # runs the startup hook
        run = app.state.store.get_run("run_old")
        events = app.state.store.get_events("run_old")

    assert run["status"] == "failed" and run["finished_at"] is not None
    assert events[-1]["seq"] == 2 and events[-1]["type"] == "run_finished"
    assert events[-1]["error"]["message"] == "server restarted"
    RunEventMessage.model_validate(events[-1])


def test_data_survives_reopening(settings):
    store = Store(settings.db_path)
    store.create_flow({"id": "a", "name": "A", "meta": {"mode": "pipeline"}})
    store.close()
    assert Store(settings.db_path).get_flow("a")["name"] == "A"


def test_a_second_server_leaves_the_first_ones_runs_alone(settings):
    first = create_app(settings)
    with TestClient(first):
        first.state.store.create_run("run_live", {"id": "flow_x"}, {})
        with TestClient(create_app(settings)):
            assert first.state.store.get_run("run_live")["status"] == "running"
    with TestClient(create_app(settings)) as after_restart:
        assert after_restart.app.state.store.get_run("run_live")["status"] == "failed"
