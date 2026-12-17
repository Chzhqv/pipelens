"""GET .../events: what a recording has so far, while the program runs and after."""

import asyncio
import json
import time
from pathlib import Path

import pytest

from pipelens.recording import live, runner
from pipelens.recording.live import BadCursor, LiveView, events_after
from pipelens.recording.runner import run_recording
from tests.importer.helpers import write_project
from tests.recording.helpers import FIXTURE_PROJECT, import_folder, record, start
from tests.recording.node_support import needs_node
from tests.recording.test_node import node_job
from tests.recording.test_runner import job_for, new_recording


@pytest.fixture
def fixture_import(client):
    return import_folder(client, FIXTURE_PROJECT)


def ask(client, import_id, recording_id, after=None) -> dict:
    response = client.get(f"/api/imports/{import_id}/recordings/{recording_id}/events",
                          params={} if after is None else {"after": after})
    assert response.status_code == 200, response.text
    return response.json()


def follow(client, import_id, recording_id, after=None, until=None, timeout_s=30) -> tuple[list[dict], dict]:
    """Ask again and again until the run has ended (or `until(events)` is true): all events, the last answer."""
    events, deadline = [], time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        answer = ask(client, import_id, recording_id, after)
        events += answer["events"]
        after = answer["cursor"]
        assert len(answer["events"]) <= live.PAGE
        if until is not None and until(events):
            return events, answer
        if answer["status"] != "running" and not answer["more"]:
            return events, answer
        if not answer["more"]:
            time.sleep(0.05)
    raise AssertionError("the recording did not end")


def brief(events) -> list[tuple]:
    return [(e["kind"], e["name"], e["depth"]) for e in events]


def line(**item) -> str:
    return json.dumps(item) + "\n"


def a_call(name, t, thread=1, **more) -> str:
    return line(k="c", q=name, f="a.py", l=1, t=t, h=thread, **more)


def an_end(name, t, thread=1, kind="r", **more) -> str:
    return line(k=kind, q=name, f="a.py", l=2, t=t, h=thread, **more)


# --------------------------------------------------------------------------- through the API


def test_calls_are_seen_while_the_program_runs_and_go_on_to_the_end(client, fixture_import):
    running = start(client, fixture_import, "python sleeper.py")
    seen, answer = follow(client, fixture_import, running["id"],
                          until=lambda events: any(e["name"] == "nap" for e in events))
    assert answer["status"] == "running"
    assert brief(seen)[:3] == [("call", "<module>", 0), ("call", "wait_forever", 1), ("call", "write_pid", 2)]
    tick = next(e for e in seen if e["name"] == "tick")
    assert (tick["function"], tick["thread"], tick["repeats"]) == ("fn:work.tick", 0, 1)
    assert ask(client, fixture_import, running["id"], answer["cursor"])["events"] == []  # nothing new: it sleeps
    client.post(f"/api/imports/{fixture_import}/recordings/{running['id']}/stop")
    rest, last = follow(client, fixture_import, running["id"], answer["cursor"])
    assert last["status"] == "stopped" and last["more"] is False
    assert [e["n"] for e in seen + rest] == list(range(1, len(seen + rest) + 1))  # nothing twice, nothing lost
    stored = client.get(f"/api/imports/{fixture_import}/recordings/{running['id']}", params={"events": 1}).json()
    assert ask(client, fixture_import, running["id"])["events"] == stored["events"]  # a newcomer gets the record


def test_a_function_the_step_map_does_not_reach_still_has_its_id(client, tmp_path):
    """The step map keeps only what it can reach by reading. A run also gets to the rest, and the whole map shows it."""
    files = {"main.py": "import tools\n\ndef main():\n    getattr(tools, 'hid' + 'den')()\n\nif __name__ == '__main__':\n    main()\n",
             "tools.py": "def hidden():\n    return 1\n"}
    import_id = import_folder(client, write_project(tmp_path / "project", files))
    assert "fn:tools.hidden" not in {f["id"] for f in client.get(f"/api/imports/{import_id}/graph").json()["functions"] if f["on_map"]}
    running = start(client, import_id, "python main.py")
    seen, _ = follow(client, import_id, running["id"])
    stored = client.get(f"/api/imports/{import_id}/recordings/{running['id']}?events=true").json()["events"]
    for events in (seen, stored):
        assert {e["function"] for e in events if e["name"] == "hidden"} == {"fn:tools.hidden"}


def test_a_run_over_the_event_limit_can_be_followed(client, fixture_import):
    running = start(client, fixture_import, "python loop.py many 8000")
    first, answer = follow(client, fixture_import, running["id"], until=bool)
    rest, last = follow(client, fixture_import, running["id"], answer["cursor"])
    assert last["status"] == "limit"
    if answer["status"] == "running":  # seen live: every call, more than the stored recording keeps
        assert [e["n"] for e in first + rest] == list(range(1, 8000 * 6 + 5))
    stored, last = follow(client, fixture_import, running["id"])
    assert 19_000 < len(stored) <= 20_000 and last["cursor"] == f"s{len(stored)}"


def test_pages_of_the_stored_recording(client, fixture_import, monkeypatch):
    done = record(client, fixture_import, "python loop.py many 20")
    monkeypatch.setattr(live, "PAGE", 50)
    events, after, pages = [], None, 0
    while True:
        answer = ask(client, fixture_import, done["id"], after)
        events, after, pages = events + answer["events"], answer["cursor"], pages + 1
        if not answer["more"]:
            break
    assert events == done["events"] and pages == 3 and answer["status"] == "finished"
    assert ask(client, fixture_import, done["id"], after)["events"] == []


def test_refusals(client, fixture_import):
    done = record(client, fixture_import, "python loop.py loop 1")
    path = f"/api/imports/{fixture_import}/recordings/{done['id']}/events"
    for wrong in ("7", "s-1", "r1", "s1 ", "s" + "9" * 40):
        assert client.get(path, params={"after": wrong}).status_code == 422, wrong
    assert client.get(path, params={"after": "s999"}).json()["events"] == []
    assert client.get(path.replace(done["id"], "rec_nope")).status_code == 404
    assert client.get(path.replace(fixture_import, "imp_nope")).status_code == 404


def test_a_deleted_recording_leaves_no_live_view(client, fixture_import):
    running = start(client, fixture_import, "python sleeper.py")
    follow(client, fixture_import, running["id"], until=bool)
    client.post(f"/api/imports/{fixture_import}/recordings/{running['id']}/stop")
    manager = client.app.state.recordings
    assert manager.live_view(running["id"]) is not None
    client.delete(f"/api/imports/{fixture_import}/recordings/{running['id']}")
    assert manager.live_view(running["id"]) is None


# --------------------------------------------------------------------------- the files as they grow


def test_no_folder_and_no_file_yet(tmp_path):
    view = LiveView(tmp_path / "events", None)
    assert view.page(0) == ([], False)
    (tmp_path / "events").mkdir()
    assert view.page(0) == ([], False)
    (tmp_path / "events" / "1.jsonl").write_text(line(proc=1, t=0, main=1) + a_call("f", 5))
    assert [e.name for e in view.page(0)[0]] == ["f"]


def test_a_half_written_line_waits_for_its_end(tmp_path):
    path, whole = tmp_path / "1.jsonl", a_call("é", 5)
    path.write_text(line(proc=1, t=0, main=1) + whole[:20])
    view = LiveView(tmp_path, None)
    assert view.page(0) == ([], False)
    with path.open("a") as handle:
        handle.write(whole[20:] + an_end("é", 6)[:-1])
    assert [e.kind for e in view.page(0)[0]] == ["call"]
    with path.open("a") as handle:
        handle.write("\n")
    assert [(e.n, e.kind) for e in view.page(1)[0]] == [(2, "return")]


def test_threads_and_processes_have_their_own_depth_and_number(tmp_path):
    (tmp_path / "20.jsonl").write_text(line(proc=20, t=3, main=1) + a_call("child", 4))
    (tmp_path / "30.jsonl").write_text(
        line(proc=30, t=0, main=1) + a_call("f", 1) + a_call("other", 2, thread=2) + a_call("g", 3)
        + an_end("other", 5, thread=2) + an_end("lost", 6) + an_end("f", 7, kind="e", x="ValueError"))
    view = LiveView(tmp_path, None)
    view.root_pid = 30
    events = view.page(0)[0]
    assert [(e.name, e.kind, e.thread, e.depth) for e in events] == [
        ("f", "call", 0, 0), ("other", "call", 1, 0), ("g", "call", 0, 1), ("child", "call", 2, 0),
        ("other", "return", 1, 0), ("f", "error", 0, 0),
    ]
    assert events[-1].error == "ValueError"


def test_calls_with_ids_name_their_caller_and_their_call(tmp_path):
    (tmp_path / "1.jsonl").write_text(
        line(proc=1, t=0, main=0) + a_call("main", 1, 0, i=7) + a_call("a", 2, 0, i=8, p=7) + a_call("b", 3, 0, i=9, p=7)
        + an_end("a", 4, 0, i=8) + an_end("a", 4, 0, i=8) + an_end("b", 5, 0, i=9))
    events = LiveView(tmp_path, None).page(0)[0]
    assert [(e.name, e.depth, e.call, e.parent) for e in events] == [
        ("main", 0, None, None), ("a", 1, None, 1), ("b", 1, None, 1), ("a", 1, 2, None), ("b", 1, 3, None)]


def test_the_live_view_ends_at_its_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "MAX_LIVE_EVENTS", 10)
    monkeypatch.setattr(live, "PIECE", 200)
    (tmp_path / "1.jsonl").write_text("".join(a_call("f", t) + an_end("f", t) for t in range(50)))
    events, more = LiveView(tmp_path, None).page(0)
    assert 10 <= len(events) < 20 and more is False


def test_what_was_not_read_at_the_end_is_still_given(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "PAGE", 3)
    monkeypatch.setattr(live, "PIECE", 100)
    path = tmp_path / "1.jsonl"
    path.write_text("".join(a_call(f"f{t}", t) for t in range(10)))
    view = LiveView(tmp_path, None)
    first, more = view.page(0)
    assert len(first) == 3 and more
    view.close()
    path.unlink()
    ended = new_recording().model_copy(update={"status": "finished"})
    names, after = [e.name for e in first], "r3.2"
    while more:
        answer = events_after(ended, view, list, after)
        names, after, more = names + [e.name for e in answer.events], answer.cursor, answer.more
    assert names == [f"f{t}" for t in range(10)]


def test_without_the_live_view_the_stored_events_go_on_by_time(tmp_path):
    (tmp_path / "1.jsonl").write_text("".join(a_call("f", t) for t in (10, 20, 30)))
    stored = LiveView(tmp_path, None).page(0)[0]
    ended = new_recording().model_copy(update={"status": "finished"})
    answer = events_after(ended, None, lambda: stored, "r40.20")
    assert [e.t_us for e in answer.events] == [30] and answer.cursor == "s3"
    assert len(events_after(ended, None, lambda: stored, "r0.0").events) == 3
    with pytest.raises(BadCursor):
        events_after(ended, None, list, "x")


def test_a_build_has_no_events_yet(tmp_path):
    building = new_recording().model_copy(update={"status": "building"})
    for view in (None, LiveView(tmp_path / "none", None)):
        answer = events_after(building, view, list, None)
        assert (answer.status, answer.events, answer.more, answer.cursor) == ("building", [], False, "r0.0")


# --------------------------------------------------------------------------- the recorders


@pytest.mark.parametrize("previews", [False, True])
async def test_values_only_with_previews_and_masked(tmp_path, monkeypatch, previews):
    monkeypatch.setattr(runner, "_remove", lambda folder: None)  # keep what the hook wrote
    job = job_for(tmp_path, "values.py", previews=previews)
    await run_recording(job)
    text = "".join(e.model_dump_json() for e in LiveView(job.events_dir, None).page(0)[0])
    assert '"name":"' in text and ("Ada" in text) is previews
    assert ("sk-" + "abcdefghijklmnop1234567890") not in text


@needs_node
async def test_node_calls_before_a_long_computation_are_seen_during_it(tmp_path):
    project: Path = tmp_path / "project"
    project.mkdir()
    (project / "busy.ts").write_text(
        "function quick(): void {}\n"
        "function compute(ms: number): void { const end = Date.now() + ms; while (Date.now() < end); }\n"
        "quick();\nquick();\ncompute(3000);\n")
    job = node_job(tmp_path, project, "busy.ts")
    task = asyncio.create_task(run_recording(job))
    while not any(e.name == "compute" for e in job.live.page(0)[0]):
        assert not task.done()
        await asyncio.sleep(0.02)
    assert [(e.kind, e.name) for e in job.live.page(0)[0]][-1] == ("call", "compute")  # it has not returned
    job.stop.set()
    assert (await task).status == "stopped"
