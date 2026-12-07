"""The code node's process gets a minimal environment, not the server's.

Only fake values are used. The child reports variable *names*, so a failing
test cannot print real secrets.
"""

import sys

import pytest

from pipelens.runner.executors.code import BASE_ENV, child_environment
from tests.executors.helpers import node, run_node
from tests.executors.test_code import write_project_file

REPORT = """
import os
outputs = {"result": {
    "names": sorted(os.environ),
    "listed": os.environ.get("PIPELENS_TEST_LISTED"),
    "key": os.environ.get("OPENROUTER_API_KEY"),
}}
"""
# Python itself may add LC_CTYPE when the locale is the plain "C" one.
ALLOWED = {*BASE_ENV, "LC_CTYPE"}


@pytest.fixture(autouse=True)
def server_variables(monkeypatch):
    """What the server has in its environment during these tests."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-key")
    monkeypatch.setenv("PIPELENS_TEST_LISTED", "listed-value")
    monkeypatch.setenv("PIPELENS_TEST_UNLISTED", "unlisted-value")


def code_node(source: str, env: list[str] | None = None) -> dict:
    settings = {"mode": "inline", "code": source, "env": env or []}
    return node("code", settings, outputs=["result"])


def report(client, env: list[str] | None = None) -> dict:
    return run_node(client, code_node(REPORT, env)).outputs["result"]


def test_by_default_only_the_base_is_passed(client):
    seen = report(client)
    assert set(seen["names"]) <= ALLOWED
    assert "PATH" in seen["names"]
    assert seen["key"] is None and seen["listed"] is None


def test_a_listed_variable_is_passed_and_nothing_else(client):
    seen = report(client, ["PIPELENS_TEST_LISTED", "PIPELENS_TEST_NOT_ON_THE_SERVER"])
    assert seen["listed"] == "listed-value"
    assert set(seen["names"]) - ALLOWED == {"PIPELENS_TEST_LISTED"}
    assert seen["key"] is None


def test_the_api_key_is_passed_only_when_listed(client):
    assert report(client, ["OPENROUTER_API_KEY"])["key"] == "fake-key"


def test_the_base_is_enough_for_imports_and_subprocesses(client):
    source = """
import json, subprocess, sys
child = subprocess.run([sys.executable, "-c", "print(6 * 7)"], capture_output=True, text=True, check=True)
shell = subprocess.run("echo shell-works", shell=True, capture_output=True, text=True, check=True)
outputs = {"result": json.loads(json.dumps([child.stdout.strip(), shell.stdout.strip()]))}
"""
    assert run_node(client, code_node(source)).outputs["result"] == ["42", "shell-works"]


@pytest.mark.parametrize("python_path", [None, sys.executable])
def test_function_mode_gets_the_same_environment(client, settings, tmp_path, python_path):
    (tmp_path / "envmod.py").write_text("import os\n\ndef names():\n    return sorted(os.environ)\n")
    write_project_file(settings, "imp1", tmp_path, python_path)
    function = {"import_id": "imp1", "module": "envmod", "qualname": "names"}
    tested = node("code", {"mode": "function", "function": function, "env": ["PIPELENS_TEST_LISTED"]}, outputs=["result"])

    names = set(run_node(client, tested).outputs["result"])
    assert names - ALLOWED == {"PIPELENS_TEST_LISTED"}


def test_missing_base_variables_are_left_out(monkeypatch):
    monkeypatch.delenv("TMPDIR", raising=False)
    assert "TMPDIR" not in child_environment([])
