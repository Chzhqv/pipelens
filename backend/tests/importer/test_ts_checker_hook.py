"""Plan 4.C, the import step: the checker is off unless asked, and any failure is one warning.

The conftest turns it off for every test; these tests turn it on (PIPELENS_TYPE_CHECK=1) where they need it.
"""

import json
import stat
from pathlib import Path

import pytest

from pipelens.importer.languages.typescript.checker import runner
from pipelens.importer.cli import main as cli_main
from pipelens.importer.pipeline import collect_all, collect_facts
from tests.importer.helpers import write_project
from tests.importer.test_api import result_of, start

needs_checker = pytest.mark.skipif(
    runner.find_node() is None or not runner.installed(), reason="Node or the checker's typescript is missing"
)

PROJECT = {
    "package.json": json.dumps({"name": "demo", "bin": {"demo": "src/main.ts"}}),
    "src/store.ts": "export class Store { put() {} }\nexport function make(): Store { return new Store(); }\n",
    "src/main.ts": "import { make } from './store.js';\nexport function run() {\n  const s = make();\n  s.put();\n}\nrun();\n",
}


def edges_of(tmp_path, project, **kwargs):
    root = write_project(tmp_path / "proj", project)
    _, graph = collect_facts(str(root), tmp_path / "imports", "imp_h", **kwargs)
    return {(e.caller.removeprefix("fn:ts:"), e.callee.removeprefix("fn:ts:"), e.confidence) for e in graph.edges}, graph


def types_warnings(done: dict) -> list[str]:
    return [w for w in done["warnings"] if "TypeScript checker" in w]


@needs_checker
def test_the_checker_is_off_unless_asked_and_adds_the_missing_arrow(tmp_path):
    plain, _ = edges_of(tmp_path, PROJECT)
    checked, _ = edges_of(tmp_path / "again", PROJECT, types=True)
    arrow = ("src/main.ts:run", "src/store.ts:Store.put", "exact")
    assert arrow not in plain and arrow in checked
    assert plain <= checked


@needs_checker
def test_the_setting_and_the_flag_turn_it_off_in_the_cli(tmp_path, monkeypatch, capsys):
    root = write_project(tmp_path / "proj", PROJECT)
    monkeypatch.setenv("PIPELENS_DATA_DIR", str(tmp_path / "data"))
    numbers = {}
    for name, env, flag in (("setting off", "0", []), ("on", "1", []), ("flag", "1", ["--no-types"])):
        monkeypatch.setenv("PIPELENS_TYPE_CHECK", env)
        assert cli_main([str(root), "--stats", *flag]) == 0
        numbers[name] = json.loads(capsys.readouterr().out)["calls_linked"]
    assert numbers["on"] == numbers["setting off"] + 1 and numbers["flag"] == numbers["setting off"]


@needs_checker
def test_the_api_import_uses_the_checker_when_the_setting_is_on(client, tmp_path, monkeypatch):
    root = write_project(tmp_path / "proj", PROJECT)
    monkeypatch.setenv("PIPELENS_TYPE_CHECK", "1")
    done = result_of(client, start(client, path=str(root)))
    assert done["status"] == "done" and types_warnings(done) == []


def api_warning(client, tmp_path, monkeypatch) -> list[str]:
    root = write_project(tmp_path / "proj", PROJECT)
    monkeypatch.setenv("PIPELENS_TYPE_CHECK", "1")
    done = result_of(client, start(client, path=str(root)))
    assert done["status"] == "done"  # the import goes on
    return types_warnings(done)


def test_no_node_is_one_warning_and_the_import_goes_on(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELENS_NODE_BIN", str(tmp_path / "no-such-node"))
    (warning,) = api_warning(client, tmp_path, monkeypatch)
    assert "Node was not found" in warning


def test_not_installed_is_one_warning_that_says_what_to_run(client, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "installed", lambda: False)
    (warning,) = api_warning(client, tmp_path, monkeypatch)
    assert "npm ci --ignore-scripts" in warning


def test_a_time_out_is_one_warning(client, tmp_path, monkeypatch):
    fake = tmp_path / "node"
    fake.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo v20.19.2; exit 0; fi\nsleep 30\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PIPELENS_NODE_BIN", str(fake))
    monkeypatch.setattr(runner, "installed", lambda: True)
    monkeypatch.setattr(runner, "DEFAULT_TIMEOUT_S", 1)
    (warning,) = api_warning(client, tmp_path, monkeypatch)
    assert "took longer than 1 seconds" in warning


def test_the_api_test_setting_leaves_the_checker_alone(client, tmp_path, monkeypatch):
    """The conftest sets PIPELENS_TYPE_CHECK=0: no warning even with no Node at all."""
    monkeypatch.setenv("PIPELENS_NODE_BIN", str(tmp_path / "no-such-node"))
    root = write_project(tmp_path / "proj", PROJECT)
    assert types_warnings(result_of(client, start(client, path=str(root)))) == []


def test_a_python_only_project_never_starts_the_checker(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELENS_TYPE_CHECK", "1")
    monkeypatch.setenv("PIPELENS_NODE_BIN", str(tmp_path / "no-such-node"))
    root = write_project(tmp_path / "proj", {"a.py": "def f():\n    return 1\n\n\ndef g():\n    return f()\n"})
    _, graph, _ = collect_all(str(root), tmp_path / "imports", "imp_py", types=True)
    assert [w for w in graph.warnings if w.code == "types"] == []


@needs_checker
def test_each_tsconfig_is_used_for_its_own_files(tmp_path):
    project = {
        "package.json": json.dumps({"name": "demo", "bin": {"demo": "src/main.ts"}}),
        "tsconfig.json": json.dumps({"compilerOptions": {"baseUrl": ".", "paths": {"@root/*": ["src/lib/*"]}}}),
        "src/lib/a.ts": "export class A { go() {} }\nexport function make(): A { return new A(); }\n",
        "src/main.ts": "import { make } from '@root/a';\nexport function run() { const a = make(); a.go(); }\nrun();\n",
        "app/tsconfig.json": json.dumps({"compilerOptions": {"baseUrl": ".", "paths": {"@app/*": ["src/ui/*"]}}}),
        "app/src/ui/b.ts": "export class B { show() {} }\nexport function build(): B { return new B(); }\n",
        "app/src/entry.ts": "import { build } from '@app/b';\nexport function start() { const b = build(); b.show(); }\nstart();\n",
    }
    root = write_project(tmp_path / "proj", project)
    _, _, facts = collect_all(str(root), tmp_path / "imports", "imp_two", types=True)
    edges = {(e.caller.removeprefix("fn:ts:"), e.callee.removeprefix("fn:ts:"), e.confidence) for e in facts.edges}
    assert ("src/main.ts:run", "src/lib/a.ts:A.go", "exact") in edges
    assert ("app/src/entry.ts:start", "app/src/ui/b.ts:B.show", "exact") in edges
