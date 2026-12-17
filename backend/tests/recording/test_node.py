"""The Node recorder (plan "stage 4", D4.2): order, lines, limits, Stop, environment, previews, refusals.

Runs only the scripts of node_project/ (a copy in the test's folder) and samples/support_bot_ts through
its offline launcher. Skipped, with the reason, when no Node 22.15+ is found (PIPELENS_NODE_BIN, then
node on PATH).
"""

import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

from pipelens.recording import node as node_recorder
from pipelens.recording.format import Recording
from pipelens.recording.offsets import NODE_EXTENSIONS, build_table
from pipelens.recording.runner import BadCommand, RecordJob, run_recording
from tests.recording.helpers import CONFIRM, SUPPORT_BOT, calls, import_folder, record, wait_dead, wait_for_file
from tests.recording.node_support import (
    NODE,
    SUPPORT_BOT_TS,
    SUPPORT_BOT_TS_COMMAND,
    copy_project,
    needs_node,
)

pytestmark = needs_node


@pytest.fixture(autouse=True)
def node_bin(monkeypatch):
    if NODE:
        monkeypatch.setenv("PIPELENS_NODE_BIN", NODE)


def new_recording(previews=False, env_names=()) -> Recording:
    return Recording(
        id="rec_000000000002", import_id="imp_x", language="node", command="node x.ts",
        env_names=list(env_names), previews=previews, status="running", exit_code=None,
        started_at="2026-12-10T00:00:00.000Z", duration_ms=None, event_count=0, dropped=0, note=None,
        stderr_tail=None, events=[],
    )


def node_job(tmp_path, project: Path, *args, timeout_s=20.0, previews=False, env_names=(), **limits) -> RecordJob:
    version = node_recorder.parse_version("v22.24.0")
    return RecordJob(
        recording=new_recording(previews, env_names),
        argv=[NODE, *args],
        root=project,
        timeout_s=timeout_s,
        events_dir=tmp_path / "events",
        prepare=node_recorder.make_prepare(version, None),
        **limits,
    )


def as_dict(recording: Recording) -> dict:
    return json.loads(recording.model_dump_json())


def tree(recording: dict) -> list[str]:
    return ["  " * e["depth"] + e["name"] for e in recording["events"] if e["kind"] == "call"]


# --------------------------------------------------------------------------- the sample


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    """support_bot_ts recorded once through the API."""
    from fastapi.testclient import TestClient

    from pipelens.config import Settings
    from pipelens.main import create_app
    from pipelens.security import TOKEN_HEADER

    settings = Settings(data_dir=tmp_path_factory.mktemp("data"))
    app = create_app(settings)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PIPELENS_LLM_PROVIDER", "openrouter")
        patch.setenv("PIPELENS_NODE_BIN", NODE)
        patch.delenv("OPENROUTER_API_KEY", raising=False)
        with TestClient(app, base_url="http://127.0.0.1:8000", headers={TOKEN_HEADER: settings.token_path.read_text()}) as client:
            import_id = import_folder(client, SUPPORT_BOT_TS)
            view = client.get(f"/api/imports/{import_id}").json()
            recording = record(client, import_id, SUPPORT_BOT_TS_COMMAND)
            base = f"/api/imports/{import_id}/recordings/{recording['id']}"
            yield {
                "view": view,
                "recording": recording,
                "tour": client.get(base + "/tour").json(),
                "overlay": client.get(base + "/overlay").json(),
                "flow": view["flow"],
                "file": json.loads((settings.recordings_dir / f"{recording['id']}.json").read_text()),
            }


def test_the_sample_gives_the_real_order(sample):
    recording = sample["recording"]
    assert recording["status"] == "finished" and recording["exit_code"] == 0, recording["note"]
    assert recording["language"] == "node"
    assert calls(recording) == [
        "main", "handleTicket", "classifyTicket", "normalise", "route", "handleShipping", "findOrderId",
        "fetchOrderStatus", "buildReply", "search", "overlap",
    ]
    assert tree(recording)[:6] == ["main", "  handleTicket", "    classifyTicket", "      normalise", "    route",
                                   "      handleShipping"]
    overlap = next(e for e in recording["events"] if e["name"] == "overlap")
    assert overlap["repeats"] == 3
    assert all(e["function"].startswith("fn:ts:") for e in recording["events"])
    assert sample["view"]["recordable"] == ["node"]


def test_every_event_points_at_a_line_inside_its_function(sample):
    functions = {}
    for node in sample["flow"]["nodes"]:
        for ref in node.get("source_refs", []):
            functions[(ref["file"], ref["line"])] = ref["end_line"]
    root = SUPPORT_BOT_TS
    for event in sample["recording"]["events"]:
        assert event["file"].endswith((".ts", ".cjs")), event
        lines = (root / event["file"]).read_text().splitlines()
        call = event if event["kind"] == "call" else next(e for e in sample["recording"]["events"] if e["n"] == event["call"])
        assert call["line"] <= event["line"] <= len(lines)
        if event["kind"] == "call":  # the first line of the function, as the map has it
            assert event["name"] in lines[event["line"] - 1] or "function" in lines[event["line"] - 1]


def test_returns_name_their_call(sample):
    events = sample["recording"]["events"]
    by_n = {e["n"]: e for e in events}
    for event in events:
        if event["kind"] == "call":
            assert "call" not in event
        else:
            assert by_n[event["call"]]["name"] == event["name"]
    assert sum(e["kind"] == "call" for e in events) == sum(e["kind"] != "call" for e in events)


def test_the_tour_stops_on_map_boxes(sample):
    boxes = {n["id"] for n in sample["flow"]["nodes"]}
    stops = sample["tour"]["stops"]
    assert stops and all(s["node_id"] in boxes for s in stops)
    assert sample["tour"]["start"] == "fn:ts:src/cli.ts:main"
    enters = [s["function"].rsplit(":", 1)[1] for s in stops if s["kind"] == "enter"]
    assert enters[:6] == ["main", "handleTicket", "classifyTicket", "normalise", "route", "handleShipping"]
    assert sample["tour"]["cut"] is None


def test_the_overlay_marks_only_the_handler_that_ran(sample):
    flow, overlay = sample["flow"], sample["overlay"]

    def box(symbol):
        return next(n["id"] for n in flow["nodes"] if any(r.get("symbol", "").endswith(symbol) for r in n.get("source_refs", [])))

    edges = {(e["source"], e["target"]): e["id"] for e in flow["edges"] if e["kind"] == "calls"}
    route = box(":route")
    assert edges[(route, box(":handleShipping"))] in overlay["used_edges"]
    assert edges[(route, box(":handleBilling"))] in overlay["unused_edges"]
    assert edges[(route, box(":handleOther"))] in overlay["unused_edges"]


def test_previews_off_leave_no_value_in_the_file(sample):
    events = [dict(event) for event in sample["file"]["events"]]
    assert all(type(event.pop("t_us")) is int for event in events)  # a time may hold the digits 1234 by chance
    stored = json.dumps(events)
    for value in ("preview", "Where is my order", "1234"):
        assert value not in stored
    assert "external_calls" not in sample["file"] and "warnings" not in sample["file"]


# --------------------------------------------------------------------------- edge cases and limits


async def test_edge_cases_order_and_overlapping_async(tmp_path):
    project = copy_project(tmp_path)
    recording = as_dict(await run_recording(node_job(tmp_path, project, "main.ts")))
    assert recording["status"] == "finished" and recording["exit_code"] == 0, recording["stderr_tail"]
    names = tree(recording)
    assert names[:5] == ["main", "  Shop.constructor", "  Shop.sell", "    Shop.price", "  double"]
    assert "  gen" in names and "  fails" in names and "  legacy" in names and "  shout" in names
    events = recording["events"]
    by_n = {e["n"]: e for e in events}
    slows = [e for e in events if e["kind"] == "call" and e["name"] == "slow"]
    inners = [e for e in events if e["kind"] == "call" and e["name"] == "inner"]
    assert [e["depth"] for e in slows] == [1, 1] and [e["depth"] for e in inners] == [2, 2]
    # y finishes first: its inner is the first inner, and its parent is the second slow call
    assert inners[0]["parent"] == slows[1]["n"] and inners[1]["parent"] == slows[0]["n"]
    error = next(e for e in events if e["kind"] == "error")
    assert (error["name"], error["error"]) == ("fails", "RangeError")
    assert by_n[error["call"]]["name"] == "fails"
    assert [e["n"] for e in events] == list(range(1, len(events) + 1))


async def test_event_limit(tmp_path):
    project = copy_project(tmp_path)
    recording = await run_recording(node_job(tmp_path, project, "loop.ts", "300", max_events=50))
    assert recording.status == "limit" and recording.event_count <= 50 and recording.dropped > 0
    assert "limit of 50 events" in recording.note


async def test_child_side_event_limit(tmp_path):
    project = copy_project(tmp_path)
    recording = await run_recording(node_job(tmp_path, project, "loop.ts", "300", child_max_events=40))
    assert recording.status == "limit" and recording.dropped > 0


async def test_depth_limit(tmp_path):
    project = copy_project(tmp_path)
    recording = as_dict(await run_recording(node_job(tmp_path, project, "deep.ts", "30", max_depth=10)))
    assert recording["status"] == "finished"
    assert max(e["depth"] for e in recording["events"]) == 9
    assert "deeper than 10" in recording["note"]


async def test_a_run_over_the_time_limit_is_killed_and_keeps_its_events(tmp_path, monkeypatch):
    project = copy_project(tmp_path)
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    job = node_job(tmp_path, project, "sleeper.ts", "spawn", timeout_s=5.0, env_names=["REC_TEST_PIDFILE"])
    recording = as_dict(await run_recording(job))
    assert recording["status"] == "timeout"
    names = calls(recording, thread=None)
    assert names[:2] == ["waitForever", "tick"] and "napperMain" in names
    for pid_file in ("pid", "pid.child"):
        assert wait_dead(int((tmp_path / pid_file).read_text())), pid_file
    assert not job.events_dir.exists()


async def test_stop_kills_the_group_and_keeps_the_events(tmp_path, monkeypatch):
    project = copy_project(tmp_path)
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    job = node_job(tmp_path, project, "sleeper.ts", "spawn", env_names=["REC_TEST_PIDFILE"])
    task = asyncio.create_task(run_recording(job))
    await asyncio.to_thread(wait_for_file, tmp_path / "pid.child")
    await asyncio.sleep(0.3)
    job.stop.set()
    recording = as_dict(await asyncio.wait_for(task, 5))
    assert recording["status"] == "stopped"
    assert calls(recording)[:2] == ["waitForever", "tick"]
    assert wait_dead(int((tmp_path / "pid").read_text()))
    assert wait_dead(int((tmp_path / "pid.child").read_text()))


async def test_the_child_gets_only_the_base_and_the_named_variables(tmp_path, monkeypatch):
    project = copy_project(tmp_path)
    monkeypatch.setenv("REC_TEST_OUT", str(tmp_path / "env.txt"))
    monkeypatch.setenv("SERVER_ONLY_VARIABLE", "x")
    recording = await run_recording(node_job(tmp_path, project, "envcheck.ts", env_names=["REC_TEST_OUT"]))
    assert recording.status == "finished", recording.stderr_tail
    names = set((tmp_path / "env.txt").read_text().split("\n"))
    assert "REC_TEST_OUT" in names and "NODE_OPTIONS" in names
    assert "SERVER_ONLY_VARIABLE" not in names and "PIPELENS_NODE_BIN" not in names
    assert not {n for n in names if n.startswith("PIPELENS_") and not n.startswith("PIPELENS_REC_")}


async def test_previews_off_store_no_values(tmp_path, monkeypatch):
    project = copy_project(tmp_path)
    secret = "s3cr" + "et-value-" + "for-test"
    monkeypatch.setenv("REC_TEST_SECRET", secret)
    recording = await run_recording(node_job(tmp_path, project, "values.ts", env_names=["REC_TEST_SECRET"]))
    stored = recording.model_dump_json()
    assert calls(as_dict(recording))[:2] == ["values", "greet"]
    assert "world" not in stored, stored
    assert all(e.preview is None for e in recording.events) and recording.external_calls == []
    assert secret not in stored and "using ***" in recording.stderr_tail


async def test_previews_on_are_cut_and_masked(tmp_path, monkeypatch):
    project = copy_project(tmp_path)
    secret = "s3cr" + "et-value-" + "for-test"
    monkeypatch.setenv("REC_TEST_SECRET", secret)
    recording = await run_recording(
        node_job(tmp_path, project, "values.ts", previews=True, env_names=["REC_TEST_SECRET"])
    )
    greet = next(e for e in recording.events if e.name == "greet" and e.kind == "call")
    assert greet.preview == "'world', '***'"
    back = next(e for e in recording.events if e.name == "greet" and e.kind == "return")
    assert back.preview == "'hello world 21'"
    assert secret not in recording.model_dump_json()
    assert len(recording.external_calls) == 1
    assert re.fullmatch(r"GET 127\.0\.0\.1:\d+/orders/1234", recording.external_calls[0].text)
    values = next(e for e in recording.events if e.name == "values" and e.kind == "call")
    assert recording.external_calls[0].caller == values.n


async def test_typescript_node_cannot_strip_is_left_alone_with_a_warning(tmp_path):
    project = copy_project(tmp_path)
    recording = await run_recording(node_job(tmp_path, project, "enums.ts"))
    assert recording.events == [] and recording.exit_code != 0
    assert recording.warnings == [
        "enums.ts uses TypeScript that Node cannot strip (enum, namespace, parameter properties); "
        "its functions are not recorded."
    ]


async def test_functions_with_an_empty_body(tmp_path):
    (tmp_path / "empty.ts").write_text(
        "function plain(): void {}\nasync function later(): Promise<void> {}\nfunction* none() {}\n"
        "plain();\nawait later();\nfor (const _ of none());\n")
    (tmp_path / "package.json").write_text('{"type": "module"}')
    recording = as_dict(await run_recording(node_job(tmp_path, tmp_path, "empty.ts")))
    assert recording["exit_code"] == 0, recording["stderr_tail"]
    assert tree(recording) == ["plain", "later", "none"]


async def test_a_file_changed_since_the_map_is_not_recorded(tmp_path):
    project = copy_project(tmp_path)
    graph_before = await _graph(project)
    (project / "loop.ts").write_text("// moved\n" + (project / "loop.ts").read_text())
    job = node_job(tmp_path, project, "loop.ts", "2")
    job.prepare = node_recorder.make_prepare((22, 24, 0), graph_before)
    recording = await run_recording(job)
    assert recording.status == "finished" and recording.events == []
    assert recording.warnings == ["loop.ts changed since the map was made; its functions are not recorded."]


async def _graph(project: Path):
    import tempfile

    from pipelens.importer.pipeline import import_project

    with tempfile.TemporaryDirectory() as scratch:
        return (await import_project(str(project), Path(scratch), "imp_t", llm=_no_llm)).graph


async def _no_llm(messages, model):
    raise RuntimeError("no model in tests")


def test_the_table_has_body_offsets_and_hashes(tmp_path):
    project = copy_project(tmp_path)
    table = build_table(project, NODE_EXTENSIONS)
    assert set(table.files) >= {"main.ts", "parts.ts", "legacy.cjs", "lib/util.ts"}
    source = (project / "parts.ts").read_bytes()
    for row in table.files["parts.ts"]:
        if row["body"] == "block":
            assert source[row["open"]:row["open"] + 1] == b"{" and source[row["close"]:row["close"] + 1] == b"}"
    assert len(table.sha256["parts.ts"]) == 64


# --------------------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    ("command", "word"),
    [("tsx src/cli.ts", "tsx"), ("npx tsx src/cli.ts", "npx"), ("npm start", "npm"), ("ts-node src/cli.ts", "ts-node"),
     ("yarn start", "yarn"), ("pnpm start", "pnpm"), ("bun src/cli.ts", "bun"), ("node --import tsx src/cli.ts", "tsx")],
)
def test_commands_through_tsx_or_a_package_manager_are_refused(command, word):
    with pytest.raises(BadCommand) as refused:
        node_recorder.check_words(command.split())
    assert str(refused.value) == (
        f"pipelens cannot record through {word}. Start it with node directly, for example: node src/cli.ts"
    )


def test_a_command_that_is_not_node_is_refused():
    with pytest.raises(BadCommand, match="A Node recording starts with node"):
        node_recorder.check_words(["python", "x.py"])


@pytest.fixture
def ts_import(client):
    return import_folder(client, SUPPORT_BOT_TS)


def url(import_id):
    return f"/api/imports/{import_id}/recordings"


def test_api_refuses_an_old_node(client, ts_import, tmp_path, monkeypatch):
    fake = tmp_path / "node"
    fake.write_text(f"#!{sys.executable}\nprint('v20.19.2')\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PIPELENS_NODE_BIN", str(fake))
    response = client.post(url(ts_import), json={"command": SUPPORT_BOT_TS_COMMAND, **CONFIRM})
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Recording needs Node 22.15 or newer; " + str(fake) + " is v20.19.2. Install a newer Node or set PIPELENS_NODE_BIN."
    )
    assert client.get(url(ts_import)).json() == []


def test_api_refuses_a_missing_node(client, ts_import, monkeypatch):
    monkeypatch.setenv("PIPELENS_NODE_BIN", "/nonexistent/pipelens-test/node")
    response = client.post(url(ts_import), json={"command": SUPPORT_BOT_TS_COMMAND, **CONFIRM})
    assert response.status_code == 422
    assert response.json()["detail"].startswith("Node was not found (/nonexistent/pipelens-test/node).")


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"command": "tsx src/cli.ts", **CONFIRM},
         "pipelens cannot record through tsx. Start it with node directly, for example: node src/cli.ts"),
        ({"command": SUPPORT_BOT_TS_COMMAND}, None),  # no confirmation
        ({"command": SUPPORT_BOT_TS_COMMAND, "language": "rust", **CONFIRM}, "This map has no Rust code to record."),
        ({"command": SUPPORT_BOT_TS_COMMAND, "language": "python", **CONFIRM}, "This map has no Python code to record."),
        ({"command": SUPPORT_BOT_TS_COMMAND, "bin": "x", **CONFIRM}, "bin: only for Rust recordings."),
    ],
)
def test_api_refusals_run_nothing(client, ts_import, body, detail):
    response = client.post(url(ts_import), json=body)
    assert response.status_code == 422, response.text
    if detail:
        assert response.json()["detail"] == detail
    assert client.get(url(ts_import)).json() == []


def test_a_python_map_has_no_node_to_record(client):
    import_id = import_folder(client, SUPPORT_BOT)
    response = client.post(url(import_id), json={"command": "node x.ts", "language": "node", **CONFIRM})
    assert (response.status_code, response.json()["detail"]) == (422, "This map has no TypeScript/JavaScript code to record.")
    assert "recordable" not in client.get(f"/api/imports/{import_id}").json()  # Python-only maps: as before


def test_api_records_and_lists_a_node_recording(client, tmp_path):
    project = copy_project(tmp_path)
    import_id = import_folder(client, project)
    assert client.get(f"/api/imports/{import_id}").json()["recordable"] == ["node"]
    done = record(client, import_id, "node loop.ts 2")
    assert done["status"] == "finished" and done["language"] == "node"
    assert calls(done) == ["loop", "tick", "tock", "tick", "tock"] or calls(done) == ["loop", "tick", "tock"]
    listed = client.get(url(import_id)).json()
    assert [r["id"] for r in listed] == [done["id"]] and listed[0]["events"] == []
