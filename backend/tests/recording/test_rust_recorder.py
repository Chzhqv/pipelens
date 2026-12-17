"""The Rust recorder (plan "stage 4", D4.3): build of an instrumented copy, order, limits, Stop, environment,
masking, refusals, fallback, and the project folder left untouched.

Builds and runs only rust_project/ (a copy in the test's folder; std only) and samples/support_bot_rs
against the stand-in crates of samples/support_bot_rs_offline (no crates.io, no cargo cache, --offline).
Skipped, with the reason, when cargo is missing (PIPELENS_CARGO_BIN, then cargo on PATH).
"""

import asyncio
import hashlib
import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipelens.config import Settings
from pipelens.recording import rust_build
from pipelens.recording.format import Recording
from pipelens.recording.runner import BadCommand, RecordJob, run_recording
from tests.recording.helpers import CONFIRM, REPO_ROOT, SUPPORT_BOT, calls, import_folder, wait_dead, wait_for_file

RUST_PROJECT = Path(__file__).with_name("rust_project")
SUPPORT_BOT_RS = REPO_ROOT / "samples" / "support_bot_rs"
OFFLINE_ARGS = ["--config", "../support_bot_rs_offline/offline.toml"]
CARGO = os.environ.get("PIPELENS_CARGO_BIN", "").strip() or shutil.which("cargo")
pytestmark = pytest.mark.skipif(not CARGO, reason="cargo not found (set PIPELENS_CARGO_BIN or put cargo on PATH)")


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    """One data folder per module, so the build copies (and their target/) are reused between tests."""
    return tmp_path_factory.mktemp("rust_data")


def copy_project(tmp_path: Path) -> Path:
    target = tmp_path / "rust_project"
    shutil.copytree(RUST_PROJECT, target, ignore=shutil.ignore_patterns("target", "Cargo.lock"))
    return target


def new_recording(env_names=(), previews=False) -> Recording:
    return Recording(
        id="rec_000000000003", import_id="imp_rustfixture", language="rust", command="order",
        env_names=list(env_names), previews=previews, status="running", exit_code=None,
        started_at="2026-12-10T00:00:00.000Z", duration_ms=None, event_count=0, dropped=0, note=None,
        stderr_tail=None, events=[],
    )


def rust_job(tmp_path, data_dir, project, *args, env_names=(), timeout_s=30.0, build_time_limit_s=None,
             previews=False, **limits) -> RecordJob:
    job = RecordJob(
        recording=new_recording(env_names, previews), argv=[], root=project, timeout_s=timeout_s,
        events_dir=tmp_path / "events", **limits,
    )
    body = SimpleNamespace(build_args=None, build_time_limit_s=build_time_limit_s, allow_network=None, bin=None)
    rust_build.plan(job, body, list(args), Settings(data_dir=data_dir))
    return job


def as_dict(recording: Recording) -> dict:
    return json.loads(recording.model_dump_json())


def tree(recording: dict, thread=0) -> list[str]:
    return ["  " * e["depth"] + e["name"] for e in recording["events"]
            if e["kind"] == "call" and (thread is None or e["thread"] == thread)]


def listing(folder: Path) -> dict[str, str]:
    """Every file under the folder with its sha256 (symlinks as their target text)."""
    result = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            result[str(path.relative_to(folder))] = "link:" + os.readlink(path)
        elif path.is_file():
            result[str(path.relative_to(folder))] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            result[str(path.relative_to(folder))] = "dir"
    return result


# --------------------------------------------------------------------------- the sample through the API


def wait_ended(client, import_id, recording_id, timeout_s=300.0) -> dict:
    import time

    deadline = time.monotonic() + timeout_s
    url = f"/api/imports/{import_id}/recordings/{recording_id}"
    seen = []
    while time.monotonic() < deadline:
        status = client.get(url).json()["status"]
        if not seen or seen[-1] != status:
            seen.append(status)
        if status not in ("building", "running"):
            got = client.get(url, params={"events": 1}).json()
            got["_seen"] = seen
            return got
        time.sleep(0.05)
    raise AssertionError("the recording did not end")


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    """support_bot_rs recorded once through the API, with the stand-ins through a build argument."""
    from fastapi.testclient import TestClient

    from pipelens.main import create_app
    from pipelens.security import TOKEN_HEADER

    settings = Settings(data_dir=tmp_path_factory.mktemp("data"))
    before = listing(SUPPORT_BOT_RS)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PIPELENS_LLM_PROVIDER", "openrouter")
        patch.delenv("OPENROUTER_API_KEY", raising=False)
        patch.setenv("PIPELENS_SERVER_ONLY_TEST_VARIABLE", "x")
        app = create_app(settings)
        with TestClient(app, base_url="http://127.0.0.1:8000", headers={TOKEN_HEADER: settings.token_path.read_text()}) as client:
            import_id = import_folder(client, SUPPORT_BOT_RS)
            view = client.get(f"/api/imports/{import_id}").json()
            started = client.post(f"/api/imports/{import_id}/recordings", json={
                "command": "Where is my order 1234?", "build_args": OFFLINE_ARGS, **CONFIRM})
            assert started.status_code == 201, started.text
            recording = wait_ended(client, import_id, started.json()["id"])
            base = f"/api/imports/{import_id}/recordings/{recording['id']}"
            yield {
                "view": view,
                "started": started.json(),
                "recording": recording,
                "tour": client.get(base + "/tour").json(),
                "overlay": client.get(base + "/overlay").json(),
                "flow": view["flow"],
                "file": json.loads((settings.recordings_dir / f"{recording['id']}.json").read_text()),
                "before": before,
                "after": listing(SUPPORT_BOT_RS),
                "settings": settings,
                "import_id": import_id,
            }


def test_the_sample_gives_the_real_order(sample):
    recording = sample["recording"]
    assert recording["status"] == "finished" and recording["exit_code"] == 0, (recording["note"], recording.get("build_log_tail"))
    assert sample["started"]["status"] == "building" and recording["_seen"][0] == "building"
    assert recording["language"] == "rust" and sample["view"]["recordable"] == ["rust"]
    assert calls(recording) == [
        "main", "Bot::new", "Bot::handle_ticket", "classify_ticket", "Category::from_reply", "Bot::log",
        "Category::label", "route", "run", "Shipping::handle", "find_order_id", "fetch_order_status", "build_reply",
        "search", "score",
    ]
    assert tree(recording)[:5] == ["main", "  Bot::new", "  Bot::handle_ticket", "    classify_ticket",
                                   "      Category::from_reply"]
    assert next(e for e in recording["events"] if e["name"] == "score")["repeats"] == 3
    label = next(e for e in recording["events"] if e["name"] == "Category::label")
    assert label["function"] == "fn:rs:src/llm/classify.rs:Category::label"  # not on the step map, but part of the project
    assert all(e["function"].startswith("fn:rs:") for e in recording["events"])
    build = recording["build"]
    assert (build["args"], build["allow_network"], build["bin"], build["time_limit_s"]) == (OFFLINE_ARGS, False, "support-bot", 300)
    assert build["duration_ms"] > 0 and "Finished" in recording["build_log_tail"]


def test_every_event_points_at_a_line_inside_its_function(sample):
    events = sample["recording"]["events"]
    by_n = {e["n"]: e for e in events}
    for event in events:
        assert event["file"].endswith(".rs")
        lines = (SUPPORT_BOT_RS / event["file"]).read_text().splitlines()
        call = event if event["kind"] == "call" else by_n[event["call"]]
        assert call["line"] <= event["line"] <= len(lines)
        if event["kind"] == "call":
            assert "fn " + call["name"].rsplit("::", 1)[-1] in lines[event["line"] - 1]
        else:
            assert lines[event["line"] - 1].strip() == "}"


def test_the_tour_stops_on_map_boxes(sample):
    boxes = {n["id"] for n in sample["flow"]["nodes"]}
    stops = sample["tour"]["stops"]
    assert stops and all(s["node_id"] in boxes for s in stops)
    assert sample["tour"]["start"] == "fn:rs:src/main.rs:main"
    enters = [s["function"].split(".rs:", 1)[1] for s in stops if s["kind"] == "enter"]
    assert enters[:4] == ["main", "Bot::new", "Bot::handle_ticket", "classify_ticket"]


def test_the_overlay_marks_the_dispatch_used_and_lists_the_missed_call(sample):
    flow, overlay = sample["flow"], sample["overlay"]

    def box(symbol):
        return next(n["id"] for n in flow["nodes"]
                    if any(r.get("symbol", "").endswith(symbol) for r in n.get("source_refs", [])))

    edges = {(e["source"], e["target"]): e["id"] for e in flow["edges"] if e["kind"] == "calls"}
    run = box(":run")
    assert edges[(run, box("Shipping::handle"))] in overlay["used_edges"]
    assert edges[(run, box("Billing::handle"))] in overlay["unused_edges"]
    assert edges[(run, box("Other::handle"))] in overlay["unused_edges"]
    missed = {(m["caller_name"], m["callee_name"]): m for m in overlay["missed"]}
    assert ("Bot::log", "Category::label") in missed
    assert missed[("Bot::log", "Category::label")]["reason"] == "not_on_map"


def test_the_project_folder_is_untouched(sample):
    assert sample["after"] == sample["before"]
    builds = sample["settings"].data_dir / "recording-builds" / sample["import_id"]
    assert (builds / "src" / "Cargo.toml").is_file() and (builds / "target").is_dir()
    assert not (SUPPORT_BOT_RS / "target").exists() and not (SUPPORT_BOT_RS / "Cargo.lock").exists()


def test_no_path_of_this_machine_in_the_stored_recording(sample):
    stored = json.dumps(sample["file"])
    assert str(Path.home()) not in stored and str(sample["settings"].data_dir) not in stored
    assert "<build copy>" in sample["recording"]["build_log_tail"]


# --------------------------------------------------------------------------- the fixture through the runner


async def test_edge_cases(tmp_path, data_dir):
    project = copy_project(tmp_path)
    recording = as_dict(await run_recording(rust_job(tmp_path, data_dir, project, "order")))
    assert recording["status"] == "finished", (recording["note"], recording.get("build_log_tail"))
    names = tree(recording)
    assert names[:5] == ["main", "  order", "    Shop::new", "    Shop::sell", "    greet"]
    assert "      Greet::hello" in names and "        Shop::name" in names
    assert "    biggest" in names and "seven" not in [n.strip() for n in names]
    steps = [e for e in recording["events"] if e["kind"] == "call" and e["name"] == "step"]
    inners = [e for e in recording["events"] if e["kind"] == "call" and e["name"] == "inner" and e["thread"] == 0]
    assert len(steps) == 2 and [e["depth"] for e in steps] == [4, 4]  # main > order > block_on > join > step
    assert inners[0]["parent"] == steps[1]["n"] and inners[1]["parent"] == steps[0]["n"]  # step(1) ends first
    panic = next(e for e in recording["events"] if e["kind"] == "error")
    assert (panic["name"], panic["error"]) == ("may_panic", "panic")
    thread = [e for e in recording["events"] if e["thread"] == 1]
    assert [e["name"] for e in thread if e["kind"] == "call"] == ["on_thread", "inner"]
    assert recording["warnings"] == ["1 const fn is not recorded."]


async def test_the_tour_plays_other_threads_and_says_so(tmp_path, data_dir):
    from pipelens.recording.to_tour import build_recorded_tour
    from tests.recording.test_node import _graph  # the same import pipeline, no model

    project = copy_project(tmp_path)
    graph = await _graph(project)
    from pipelens.importer.to_flow import to_flow  # noqa: F401  (the map comes from import_project)
    import tempfile

    from pipelens.importer.pipeline import import_project

    with tempfile.TemporaryDirectory() as scratch:
        result = await import_project(str(project), Path(scratch), "imp_t", llm=_no_llm)
    job = rust_job(tmp_path, data_dir, project, "order")
    job.graph = graph
    recording = await run_recording(job)
    tour = build_recorded_tour(recording, result.graph, result.flow)
    texts = [s.text for s in tour.stops]
    assert any(t.endswith("(on thread 1)") for t in texts)


async def _no_llm(messages, model):
    raise RuntimeError("no model in tests")


async def test_event_limit(tmp_path, data_dir):
    project = copy_project(tmp_path)
    recording = await run_recording(rust_job(tmp_path, data_dir, project, "loop", "300", max_events=50))
    assert recording.status == "limit" and recording.event_count <= 50 and recording.dropped > 0


async def test_child_side_event_limit(tmp_path, data_dir):
    project = copy_project(tmp_path)
    recording = await run_recording(rust_job(tmp_path, data_dir, project, "loop", "300", child_max_events=40))
    assert recording.status == "limit" and recording.dropped > 0


async def test_depth_limit(tmp_path, data_dir):
    project = copy_project(tmp_path)
    recording = as_dict(await run_recording(rust_job(tmp_path, data_dir, project, "deep", "30", max_depth=10)))
    assert recording["status"] == "finished"
    assert max(e["depth"] for e in recording["events"]) == 9 and "deeper than 10" in recording["note"]


async def test_a_run_over_the_time_limit_is_killed_and_keeps_its_events(tmp_path, data_dir, monkeypatch):
    project = copy_project(tmp_path)
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    job = rust_job(tmp_path, data_dir, project, "sleep", timeout_s=2.0, env_names=["REC_TEST_PIDFILE"])
    recording = as_dict(await run_recording(job))
    assert recording["status"] == "timeout"
    assert calls(recording)[:3] == ["main", "sleep_forever", "nap"]
    assert wait_dead(int((tmp_path / "pid").read_text()))


async def test_stop_while_running(tmp_path, data_dir, monkeypatch):
    project = copy_project(tmp_path)
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    job = rust_job(tmp_path, data_dir, project, "sleep", env_names=["REC_TEST_PIDFILE"])
    task = asyncio.create_task(run_recording(job))
    await asyncio.to_thread(wait_for_file, tmp_path / "pid", 120)
    job.stop.set()
    recording = as_dict(await asyncio.wait_for(task, 10))
    assert recording["status"] == "stopped" and calls(recording)[:2] == ["main", "sleep_forever"]
    assert wait_dead(int((tmp_path / "pid").read_text()))


async def test_stop_during_the_build(tmp_path, data_dir, monkeypatch):
    project = copy_project(tmp_path)
    monkeypatch.setenv("REC_TEST_BUILD_SLEEP", "60")
    job = rust_job(tmp_path, data_dir, project, "order", env_names=["REC_TEST_BUILD_SLEEP"])
    task = asyncio.create_task(run_recording(job))
    await asyncio.sleep(3)
    job.stop.set()
    recording = await asyncio.wait_for(task, 10)
    assert recording.status == "stopped" and recording.note == "Stopped by you during the build."
    assert recording.events == []


async def test_the_build_time_limit(tmp_path, data_dir, monkeypatch):
    project = copy_project(tmp_path)
    monkeypatch.setenv("REC_TEST_BUILD_SLEEP", "60")
    job = rust_job(tmp_path, data_dir, project, "order", env_names=["REC_TEST_BUILD_SLEEP"], build_time_limit_s=5)
    recording = await asyncio.wait_for(run_recording(job), 30)
    assert recording.status == "build_failed"
    assert recording.note == "The build took longer than the limit of 5 s."


async def test_environment_of_the_build_and_the_run(tmp_path, data_dir, monkeypatch):
    project = copy_project(tmp_path)
    monkeypatch.setenv("REC_TEST_OUT", str(tmp_path / "run.txt"))
    monkeypatch.setenv("REC_TEST_BUILD_OUT", str(tmp_path / "build.txt"))
    monkeypatch.setenv("SERVER_ONLY_VARIABLE", "x")
    job = rust_job(tmp_path, data_dir, project, "env", env_names=["REC_TEST_OUT", "REC_TEST_BUILD_OUT"])
    recording = await run_recording(job)
    assert recording.status == "finished", recording.build_log_tail
    run = set((tmp_path / "run.txt").read_text().split("\n"))
    build = set((tmp_path / "build.txt").read_text().split("\n"))
    assert "REC_TEST_OUT" in run and "SERVER_ONLY_VARIABLE" not in run
    assert "REC_TEST_BUILD_OUT" in build and "SERVER_ONLY_VARIABLE" not in build
    assert not {n for n in run | build if n.startswith("PIPELENS_") and not n.startswith("PIPELENS_REC_")}


async def test_secrets_are_masked_in_the_build_log_and_stderr(tmp_path, data_dir, monkeypatch):
    project = copy_project(tmp_path)
    secret = "s3cr" + "et-value-" + "for-test"
    monkeypatch.setenv("REC_TEST_SECRET", secret)
    recording = await run_recording(rust_job(tmp_path, data_dir, project, "secret", env_names=["REC_TEST_SECRET"]))
    assert recording.status == "finished"
    assert "building with ***" in recording.build_log_tail and "using ***" in recording.stderr_tail
    assert secret not in recording.model_dump_json()


async def test_previews_are_not_recorded_for_rust(tmp_path, data_dir):
    project = copy_project(tmp_path)
    job = rust_job(tmp_path, data_dir, project, "loop", "2", previews=True)
    assert job.recording.previews is False
    recording = await run_recording(job)
    assert "Rust recordings have no value previews." in recording.warnings
    assert all(e.preview is None for e in recording.events)


async def test_fallback_when_the_instrumented_copy_does_not_compile(tmp_path, data_dir, monkeypatch):
    project = copy_project(tmp_path)
    # a wrapper that cannot compile, so the first build fails and the guard-only retry must take over
    monkeypatch.setattr(rust_build, "ASYNC_OPEN", " ::pipelens_trace::NoSuchWrapper::new({index}, async move {{")
    recording = as_dict(await run_recording(rust_job(tmp_path, data_dir, project, "order")))
    assert recording["status"] == "finished", recording.get("build_log_tail")
    assert any(w.startswith("The instrumented build did not compile; recorded again with simple guards")
               for w in recording["warnings"])
    assert "step" in calls(recording)


async def test_a_build_that_fails_twice_ends_as_build_failed(tmp_path, data_dir):
    project = copy_project(tmp_path)
    (project / "src" / "parts.rs").write_text((project / "src" / "parts.rs").read_text() + "\nfn broken( {\n")
    recording = await run_recording(rust_job(tmp_path, data_dir, project, "order"))
    assert recording.status == "build_failed" and recording.events == []
    assert recording.note.startswith("The build failed after ") and recording.note.endswith("; see the build log.")
    assert "error" in recording.build_log_tail


def test_copy_never_follows_links_out_of_the_project(tmp_path):
    project = copy_project(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("not the project's")
    (project / "link_out.txt").symlink_to(outside)
    (project / "link_in.txt").symlink_to(project / "README.md")
    (project / "target").mkdir()
    (project / "target" / "junk").write_text("x")
    copy = tmp_path / "copy"
    left_out = rust_build.copy_project(project, copy)
    assert left_out == ["link_out.txt"]
    assert (copy / "link_in.txt").read_text() == (project / "README.md").read_text()
    assert not (copy / "link_in.txt").is_symlink() and not (copy / "target").exists()


def test_build_args_are_words_and_relative_paths_are_resolved(tmp_path):
    project = copy_project(tmp_path)
    args = rust_build.resolve_build_args(["--config", "README.md", "--features=x", "--jobs", "2"], project)
    assert args == ["--config", str(project / "README.md"), "--features=x", "--jobs", "2"]
    with pytest.raises(BadCommand, match="--target-dir"):
        rust_build.resolve_build_args(["--target-dir=/tmp/x"], project)


# --------------------------------------------------------------------------- refusals through the API


def url(import_id):
    return f"/api/imports/{import_id}/recordings"


def test_several_programs_need_a_bin(client, tmp_path):
    project = copy_project(tmp_path)
    (project / "src" / "bin").mkdir()
    (project / "src" / "bin" / "other.rs").write_text("fn main() {}\n")
    import_id = import_folder(client, project)
    response = client.post(url(import_id), json={"command": "", **CONFIRM})
    # the UI reads the program names out of this text: keep it stable
    assert (response.status_code, response.json()["detail"]) == (
        422, "The package has several programs (fixture, other). Choose one with 'bin'."
    )
    unknown = client.post(url(import_id), json={"command": "", "bin": "nope", **CONFIRM})
    assert unknown.json()["detail"] == "The package has no program called 'nope'. It has: fixture, other."
    assert client.get(url(import_id)).json() == []


def test_cargo_missing_is_a_clear_refusal(client, tmp_path, monkeypatch):
    import_id = import_folder(client, copy_project(tmp_path))
    monkeypatch.setenv("PIPELENS_CARGO_BIN", "/nonexistent/pipelens-test/cargo")
    response = client.post(url(import_id), json={"command": "order", **CONFIRM})
    assert (response.status_code, response.json()["detail"]) == (
        422, "cargo was not found. Install Rust (https://rustup.rs) or set PIPELENS_CARGO_BIN."
    )


def test_no_cargo_toml(client, tmp_path):
    project = copy_project(tmp_path)
    (project / "Cargo.toml").unlink()
    import_id = import_folder(client, project)
    response = client.post(url(import_id), json={"command": "order", **CONFIRM})
    assert response.json()["detail"] == "The project folder has no Cargo.toml, so it cannot be built."


def test_no_confirmation_and_a_python_map(client, tmp_path):
    import_id = import_folder(client, copy_project(tmp_path))
    assert client.post(url(import_id), json={"command": "order"}).status_code == 422
    python = import_folder(client, SUPPORT_BOT)
    response = client.post(url(python), json={"command": "x", "language": "rust", **CONFIRM})
    assert response.json()["detail"] == "This map has no Rust code to record."
    response = client.post(url(python), json={"command": "python x.py", "build_args": ["--release"], **CONFIRM})
    assert response.json()["detail"] == "build_args: only for Rust recordings."


def test_a_recording_through_the_api_goes_building_running_finished(client, tmp_path):
    import_id = import_folder(client, copy_project(tmp_path))
    started = client.post(url(import_id), json={"command": "loop 2", "build_time_limit_s": 120, **CONFIRM})
    assert started.status_code == 201 and started.json()["status"] == "building"
    assert client.delete(f"{url(import_id)}/{started.json()['id']}").status_code == 409
    done = wait_ended(client, import_id, started.json()["id"])
    assert done["status"] == "finished" and done["_seen"][0] == "building"
    assert done["build"]["time_limit_s"] == 120
    assert calls(done) == ["main", "looping", "tick", "tock", "tick", "tock"]
