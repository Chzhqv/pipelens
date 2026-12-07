"""Code node: inline and function mode, timeout and cancel."""

import json
import os
import sys
import time

import pytest

from pipelens.importer.fetch import fetch_project
from pipelens.importer.fetch import write_project_file as write_importer_project_file
from tests.conftest import REPO_ROOT
from tests.executors.helpers import node, run_node, wrap
from tests.runs_util import read_events, start_run


def code_node(source: str, inputs=(), outputs=("result",), **settings) -> dict:
    return node("code", {"mode": "inline", "code": source, **settings}, inputs, outputs)


def function_node(qualname: str, inputs=(), outputs=("result",), module="tools.maths") -> dict:
    function = {"import_id": "imp1", "module": module, "qualname": qualname}
    return node("code", {"mode": "function", "function": function}, inputs, outputs)


def is_alive(pid: int) -> bool:
    """False once the process is gone (a zombie counts as gone)."""
    try:
        with open(f"/proc/{pid}/stat") as stat:
            return stat.read().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def wait_until(check, seconds: float = 5) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_inline_inputs_are_variables(client):
    result = run_node(client, code_node('outputs = {"result": a + b}', ["a", "b"]), {"a": 2, "b": 3})
    assert result.outputs == {"result": 5}


def test_print_goes_to_the_log_not_the_result(client):
    source = 'import os\nprint("hello")\nos.system("echo from-shell")\noutputs = {"result": 1}'
    result = run_node(client, code_node(source))
    assert result.outputs == {"result": 1}
    assert "hello" in result.logs[0] and "from-shell" in result.logs[0]


def test_error_has_the_traceback(client):
    result = run_node(client, code_node('def f():\n    raise KeyError("nope")\nf()'))
    assert result.status == "failed" and result.error["kind"] == "code"
    assert result.error["message"] == "KeyError: 'nope'"
    assert "Traceback" in result.error["detail"] and "<code node>" in result.error["detail"]


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("x = 1", "assign a dict to `outputs`"),
        ('outputs = {"other": 1}', "did not set these outputs: result"),
        ('outputs = {"result": object()}', "cannot be turned into JSON"),
        ("import sys\nsys.exit(3)", "SystemExit"),
        ("import os\nos._exit(7)", "without a result"),
    ],
)
def test_bad_results(client, source, message):
    result = run_node(client, code_node(source))
    assert result.error["kind"] == "code"
    assert message in result.error["message"]


def test_endless_loop_is_killed_after_the_timeout(client, tmp_path):
    pid_file = tmp_path / "pid"
    source = f'import os\nopen({str(pid_file)!r}, "w").write(str(os.getpid()))\nwhile True: pass'
    started = time.monotonic()
    result = run_node(client, code_node(source, timeout_s=1))

    assert 1 <= time.monotonic() - started < 3
    assert result.error["kind"] == "timeout" and result.status == "failed"
    assert not is_alive(int(pid_file.read_text()))


def test_cancel_kills_the_child_and_its_children(client, tmp_path):
    pid_file = tmp_path / "pids"
    source = f"""
import json, os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
with open({str(pid_file)!r} + ".tmp", "w") as f:
    json.dump([os.getpid(), child.pid], f)
os.rename({str(pid_file)!r} + ".tmp", {str(pid_file)!r})
time.sleep(30)
"""
    run_id = start_run(client, wrap(code_node(source, timeout_s=60)))
    assert wait_until(pid_file.exists)
    pids = json.loads(pid_file.read_text())

    started = time.monotonic()
    client.post(f"/api/runs/{run_id}/cancel")
    events = read_events(client, run_id)

    assert time.monotonic() - started < 2
    assert events[-1]["status"] == "cancelled"
    assert wait_until(lambda: not any(is_alive(pid) for pid in pids))


def test_a_leftover_child_process_does_not_block_the_node(client):
    source = """
import subprocess, sys
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
outputs = {"result": "done"}
"""
    started = time.monotonic()
    assert run_node(client, code_node(source)).outputs == {"result": "done"}
    assert time.monotonic() - started < 3


def write_project_file(settings, import_id: str, root, python_path: str | None = None) -> None:
    """What the importer writes after fetching a project."""
    folder = settings.imports_dir / import_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "project.json").write_text(json.dumps({"root": str(root), "python_path": python_path}))


@pytest.fixture
def project(settings):
    """A tiny imported project, registered as import "imp1". Returns its root."""
    root = settings.data_dir.parent / "project"
    package = root / "tools"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "maths.py").write_text(
        """
from dataclasses import dataclass

@dataclass
class Pair:
    low: int
    high: int

def add(a, b):
    return a + b

def split(a, b):
    return {"low": min(a, b), "high": max(a, b)}

def pair(a, b):
    return Pair(a, b)

async def later(a, b):
    return a * b

class Greeter:
    def greet(self, a, b):
        return f"{a} {b}"

    @staticmethod
    def shout(a, b):
        return f"{a}{b}!"
"""
    )
    write_project_file(settings, "imp1", root)
    return root


@pytest.mark.parametrize(
    ("qualname", "expected"),
    [("add", 5), ("pair", {"low": 2, "high": 3}), ("later", 6), ("Greeter.greet", "2 3"), ("Greeter.shout", "23!")],
)
def test_function_mode(client, project, qualname, expected):
    result = run_node(client, function_node(qualname, ["a", "b"]), {"a": 2, "b": 3})
    assert result.outputs == {"result": expected}


def test_function_with_several_output_ports(client, project):
    tested = function_node("split", ["a", "b"], ["low", "high"])
    assert run_node(client, tested, {"a": 9, "b": 1}).outputs == {"low": 1, "high": 9}


@pytest.mark.parametrize("python_path", [None, sys.executable])
def test_a_function_from_the_sample_library(client, settings, python_path):
    """With a custom python, code_host runs by file path instead of `-m`."""
    write_project_file(settings, "imp1", REPO_ROOT / "samples" / "no_entry_lib", python_path)
    tested = function_node("slugify", ["text"], module="textlib.clean")
    assert run_node(client, tested, {"text": "Hello World"}).outputs == {"result": "hello-world"}


def test_project_json_from_the_real_importer(client, settings):
    """The two tracks agree: a module name from the importer is importable from its root."""
    project = fetch_project(str(REPO_ROOT / "samples" / "no_entry_lib"), settings.imports_dir, "imp1")
    write_importer_project_file(settings.imports_dir / "imp1", project.import_root, None)
    tested = function_node("word_count", ["text"], module="textlib.stats")
    assert run_node(client, tested, {"text": "one two three"}).outputs == {"result": 3}


def test_a_python_path_that_cannot_start(client, settings, project):
    write_project_file(settings, "imp1", project, "/no/such/python")
    result = run_node(client, function_node("add", ["a", "b"]), {"a": 1, "b": 2})
    assert result.error["kind"] == "code" and "Could not start Python" in result.error["message"]


@pytest.mark.parametrize(
    "content",
    [None, "not json", "{}", '{"root": "/no/such/folder", "python_path": null}', '{"root": ".", "python_path": null}'],
)
def test_missing_or_invalid_project_json_is_not_guessed_around(client, settings, content):
    folder = settings.imports_dir / "imp1"
    (folder / "tools").mkdir(parents=True)  # code that must NOT be picked up
    (folder / "tools" / "maths.py").write_text("def add():\n    return 1\n")
    if content is not None:
        (folder / "project.json").write_text(content)
    result = run_node(client, function_node("add"))
    assert result.error["kind"] == "code"
    assert result.error["message"] == "Import imp1 not found or incomplete. Re-import the project."


def test_missing_package_gets_a_hint(client, project):
    (project / "needs.py").write_text("import not_a_real_package\n\ndef f():\n    pass\n")
    result = run_node(client, function_node("f", module="needs"))
    assert "ModuleNotFoundError" in result.error["message"]
    assert "pipelens' .venv" in result.error["message"]


def test_the_server_environment_is_not_changed(client):
    before = os.getcwd()
    run_node(client, code_node('import os\nos.chdir("/")\noutputs = {"result": 1}'))
    assert os.getcwd() == before
