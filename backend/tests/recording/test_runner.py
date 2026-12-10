"""The recorder itself: time limit, process groups, child processes, previews, environment, limits, repeats.

These run the scripts of fixture_project/ straight through the runner, so time limits can be a second or two.
"""

import asyncio
import json
import os
import sys

import pytest

from pipelens.recording.format import Recording
from pipelens.recording.runner import RecordJob, child_env, run_recording
from tests.recording.helpers import FIXTURE_PROJECT, calls, wait_dead, wait_for_file


def new_recording(previews=False, env_names=()) -> Recording:
    return Recording(
        id="rec_000000000001", import_id="imp_x", language="python", command="python x.py",
        env_names=list(env_names), previews=previews, status="running", exit_code=None,
        started_at="2026-12-09T00:00:00.000Z", duration_ms=None, event_count=0, dropped=0, note=None,
        stderr_tail=None, events=[],
    )


def job_for(tmp_path, *args, timeout_s=20.0, previews=False, env_names=(), **limits) -> RecordJob:
    return RecordJob(
        recording=new_recording(previews, env_names),
        argv=[sys.executable, *args],
        root=FIXTURE_PROJECT,
        timeout_s=timeout_s,
        events_dir=tmp_path / "events",
        **limits,
    )


def as_dict(recording: Recording) -> dict:
    return recording.model_dump(mode="json")


async def test_a_run_over_the_time_limit_is_killed_and_keeps_its_events(tmp_path, monkeypatch):
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    job = job_for(tmp_path, "sleeper.py", "spawn", timeout_s=1.5, env_names=["REC_TEST_PIDFILE"])
    recording = await run_recording(job)
    assert recording.status == "timeout"
    assert recording.note.startswith("Stopped at the time limit of 1.5 s; kept ")
    assert 1400 <= recording.duration_ms < 5000
    names = calls(as_dict(recording), thread=None)
    assert names[:4] == ["<module>", "wait_forever", "write_pid", "tick"] and "nap" in names
    assert "napper_main" in names  # the child Python was recorded too, before it was killed
    for pid_file in ("pid", "pid.child"):
        assert wait_dead(int((tmp_path / pid_file).read_text())), pid_file
    assert not job.events_dir.exists()


async def test_stop_kills_the_group_and_keeps_the_events(tmp_path, monkeypatch):
    monkeypatch.setenv("REC_TEST_PIDFILE", str(tmp_path / "pid"))
    job = job_for(tmp_path, "sleeper.py", "spawn", env_names=["REC_TEST_PIDFILE"])
    task = asyncio.create_task(run_recording(job))
    await asyncio.to_thread(wait_for_file, tmp_path / "pid.child")
    await asyncio.sleep(0.3)  # the hook flushes at least every 0.1 s
    job.stop.set()
    recording = await asyncio.wait_for(task, 5)
    assert recording.status == "stopped" and recording.note.startswith("Stopped by you after ")
    assert calls(as_dict(recording))[:4] == ["<module>", "wait_forever", "write_pid", "tick"]
    assert wait_dead(int((tmp_path / "pid").read_text()))
    assert wait_dead(int((tmp_path / "pid.child").read_text()))


async def test_a_child_python_is_recorded_too(tmp_path):
    recording = as_dict(await run_recording(job_for(tmp_path, "spawner.py")))
    assert recording["status"] == "finished" and recording["exit_code"] == 0
    assert calls(recording, thread=0) == ["<module>", "parent", "step", "step"]  # the main script's top level too
    child = [e for e in recording["events"] if e["thread"] != 0]
    assert {e["thread"] for e in child} == {1}
    assert [e["name"] for e in child if e["kind"] == "call"] == ["<module>", "child_work", "step"]
    assert [e["depth"] for e in child if e["kind"] == "call"] == [0, 1, 2]
    assert [e["n"] for e in recording["events"]] == list(range(1, len(recording["events"]) + 1))
    times = [e["t_us"] for e in recording["events"]]
    assert times == sorted(times)


async def test_previews_off_store_nothing_and_never_call_repr(tmp_path, monkeypatch):
    monkeypatch.setenv("REC_TEST_MARK", str(tmp_path / "mark"))
    recording = await run_recording(job_for(tmp_path, "values.py", env_names=["REC_TEST_MARK"]))
    assert recording.status == "finished"
    assert not list(tmp_path.glob("mark.*"))  # Loud.__repr__ / __str__ never ran
    assert all(event.preview is None for event in recording.events)
    error = next(e for e in recording.events if e.kind == "error")
    assert (error.name, error.error) == ("fail", "KeyError")
    assert "4711" not in recording.model_dump_json() and "secret message" not in recording.model_dump_json()


async def test_previews_on_are_cut_and_masked(tmp_path, monkeypatch):
    monkeypatch.setenv("REC_TEST_MARK", str(tmp_path / "mark"))
    recording = await run_recording(job_for(tmp_path, "values.py", previews=True, env_names=["REC_TEST_MARK"]))
    greet = next(e for e in recording.events if e.kind == "call" and e.name == "greet")
    assert greet.preview.startswith("name='Ada xxx")
    assert len(greet.preview) <= 80
    back = next(e for e in recording.events if e.kind == "return" and e.name == "greet")
    assert back.preview.startswith("'hello Ada xxx") and len(back.preview) <= 80
    text = recording.model_dump_json()
    assert ("sk-" + "abcdefghijklmnop1234567890") not in text
    token = next(e for e in recording.events if e.kind == "call" and e.name == "values_main")
    assert token.preview == ""  # values_main has no arguments
    long = await run_recording(job_for(tmp_path, "-c", "", previews=True))  # nothing to record
    assert long.events == []


async def test_previews_on_mask_key_like_text(tmp_path):
    from pipelens.recording.mask import mask

    assert mask("key " + "sk-" + "abcdefghijklmnop1234567890" + " end") == "key *** end"
    assert "abc.def-ghi123" not in mask("Authorization: Bearer abc.def-ghi123")
    assert mask("Bearer abc.def-ghi123") == "Bearer ***"
    assert mask("api_key=hunter2hunter2") == "api_key=***"
    assert mask("/home/user/projects/some_long_folder_name/file.py") == "/home/user/projects/some_long_folder_name/file.py"
    assert mask("value 1234", ["1234"]) == "value ***"


async def test_the_child_gets_only_the_base_and_the_named_variables(tmp_path, monkeypatch):
    out = tmp_path / "env.txt"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-" + "or-not-for-the-child-0123456789")
    monkeypatch.setenv("SOME_SERVER_SETTING", "server-only")
    monkeypatch.setenv("REC_TEST_OUT", str(out))
    monkeypatch.setenv("NAMED_VALUE", "named-value-9876")
    job = job_for(tmp_path, "envcheck.py", env_names=["REC_TEST_OUT", "NAMED_VALUE"])
    recording = await run_recording(job)
    names = set(out.read_text().split("\n"))
    assert {"REC_TEST_OUT", "NAMED_VALUE", "PYTHONPATH"} <= names
    assert "OPENROUTER_API_KEY" not in names and "SOME_SERVER_SETTING" not in names
    allowed = {"PATH", "HOME", "LANG", "LC_ALL", "PYTHONIOENCODING", "TMPDIR", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE",
               "REC_TEST_OUT", "NAMED_VALUE", "LC_CTYPE"}
    assert {n for n in names if not n.startswith("PIPELENS_REC_")} <= allowed
    stored = recording.model_dump_json()
    assert "named-value-9876" not in stored and str(out) not in stored
    assert recording.env_names == ["REC_TEST_OUT", "NAMED_VALUE"]


def test_child_env_never_copies_the_server_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "x" * 10)
    monkeypatch.setenv("PYTHONPATH", "/user/path")
    env = child_env([], tmp_path, tmp_path, False, max_depth=200, child_max_events=10, t0_ns=1)
    assert "OPENROUTER_API_KEY" not in env
    assert env["PYTHONPATH"].endswith("python_hook")  # the user's PYTHONPATH only when named
    named = child_env(["PYTHONPATH"], tmp_path, tmp_path, False, max_depth=200, child_max_events=10, t0_ns=1)
    assert named["PYTHONPATH"].endswith("python_hook" + os.pathsep + "/user/path")


async def test_repeats_fold_a_loop(tmp_path):
    recording = await run_recording(job_for(tmp_path, "loop.py", "loop", "100"))
    events = [(e.kind, e.name, e.depth, e.repeats) for e in recording.events]
    assert events == [
        ("call", "<module>", 0, 1),
        ("call", "loop", 1, 1),
        ("call", "tick", 2, 100),
        ("call", "step", 3, 1),
        ("return", "step", 3, 1),
        ("return", "tick", 2, 100),
        ("call", "step", 2, 1),
        ("return", "step", 2, 1),
        ("return", "loop", 1, 1),
        ("return", "<module>", 0, 1),
    ]
    assert recording.dropped == 0


async def test_event_limit_stops_recording_and_counts_the_rest(tmp_path):
    recording = await run_recording(job_for(tmp_path, "loop.py", "many", "50", max_events=40))
    assert recording.status == "limit"
    assert recording.event_count == len(recording.events) <= 40
    assert recording.dropped == 50 * 6 + 4 - len(recording.events)  # many() and the top level: 4 more
    assert [(e.kind, e.name) for e in recording.events[-2:]] == [("return", "many"), ("return", "<module>")]
    assert "limit of 40 events" in recording.note


async def test_child_side_event_limit(tmp_path):
    recording = await run_recording(job_for(tmp_path, "loop.py", "many", "50", child_max_events=20))
    assert recording.status == "limit"
    assert recording.dropped > 0
    depths = [e.depth for e in recording.events]
    assert depths[0] == 0 and recording.events[-1].name == "<module>"  # open calls still end


async def test_depth_limit(tmp_path):
    recording = await run_recording(job_for(tmp_path, "loop.py", "deep", "250", max_depth=200))
    assert recording.status == "finished"
    assert max(e.depth for e in recording.events) == 199
    assert recording.event_count == 400
    assert recording.dropped == 52  # the top level and deep(250) .. deep(0) are 252 calls; 200 are kept
    assert "deeper than 200" in recording.note


async def test_a_command_that_cannot_start_fails_plainly(tmp_path):
    job = job_for(tmp_path, "x.py")
    job.argv = ["/does/not/exist/python"]
    recording = await run_recording(job)
    assert recording.status == "failed" and "Could not start the command" in recording.note


async def test_exit_code_and_stderr_tail_are_kept_and_masked(tmp_path, monkeypatch):
    monkeypatch.setenv("NAMED_SECRET", "abc-secret-value")
    script = "import os,sys; print('boom', os.environ['NAMED_SECRET'], 'sk-'+'abcdefghijklmnop12345678', file=sys.stderr); sys.exit(3)"
    recording = await run_recording(job_for(tmp_path, "-c", script, env_names=["NAMED_SECRET"]))
    assert (recording.status, recording.exit_code) == ("finished", 3)
    assert recording.stderr_tail == "boom *** ***"
    assert recording.note.startswith("The program ended with exit code 3")


@pytest.mark.parametrize("version_ok", [sys.version_info >= (3, 8)])
def test_hook_is_plain_python(version_ok):
    """The child side may use only the standard library."""
    import ast
    from pathlib import Path

    from pipelens.recording.runner import HOOK_DIR

    tree = ast.parse((HOOK_DIR / "sitecustomize.py").read_text())
    imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported <= set(sys.stdlib_module_names)
    assert [p.name for p in Path(HOOK_DIR).glob("*.py")] == ["sitecustomize.py"]
    assert version_ok
    json.dumps({})
