"""GET /api/imports/{id}/graph: the whole project in one answer, checked against the stored facts."""

import sqlite3

import pytest

from pipelens.architecture.graph import first_sentence
from pipelens.importer.repo import ImportRepo
from tests.architecture.test_api import TS, start
from tests.importer.helpers import write_project

PROJECT = {
    "app/main.py": 'from app.core import Bot, helper\n\ndef run():\n    """Start it.\n\n    More."""\n    Bot().ask()\n    helper()\n\n'
    "if __name__ == '__main__':\n    run()\n",
    "app/core.py": "import requests\n\nclass Bot:\n    def ask(self):\n        def inner():\n            return helper()\n        return inner()\n\n"
    "def helper():\n    return requests.get('https://example.com')\n",
    "tools/gen.py": "def gen():\n    return 1\n",
    "web/a.ts": "export function a() {\n  return 1\n}\n",
}


@pytest.fixture
def project(client, tmp_path):
    return start(client, write_project(tmp_path / "proj", PROJECT))


def graph_of(client, import_id) -> dict:
    response = client.get(f"/api/imports/{import_id}/graph")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("sample", [True, False])
def test_the_graph_holds_the_facts(client, settings, project, sample):
    import_id = start(client, TS) if sample else project
    graph, facts = graph_of(client, import_id), ImportRepo(settings.db_path).get_project_facts(import_id)
    assert set(graph) == {"import_id", "project", "source", "architecture", "files", "functions", "calls", "externals"}
    assert graph["import_id"] == import_id and graph["project"] == facts.project
    assert graph["source"] == client.get(f"/api/imports/{import_id}").json()["source"]
    assert graph["architecture"] == client.get(f"/api/imports/{import_id}/architecture").json()

    files, functions, parts = graph["files"], graph["functions"], graph["architecture"]["parts"]
    assert [f["path"] for f in files] == facts.files
    assert all(f["path"] in parts[f["part"]]["files"] for f in files)
    assert [(f["id"], files[f["file"]]["path"]) for f in functions] == [(f.id, f.file) for f in facts.functions]
    assert [f["id"] for f in functions if f["on_map"]] == facts.reachable
    assert [f["id"] for f in functions if f["entry"]] == [r.function for r in facts.roots]

    calls = graph["calls"]
    assert set(calls) == {"caller", "callee", "line", "confidence"} and facts.edges
    names = ["exact", "likely", "unknown"]
    edges = zip(calls["caller"], calls["callee"], calls["line"], calls["confidence"], strict=True)
    assert [(functions[a]["id"], functions[b]["id"], line, names[c]) for a, b, line, c in edges] == [
        (e.caller, e.callee, e.line, e.confidence) for e in facts.edges
    ]
    assert [(functions[e["function"]]["id"], e["kind"], e["library"], e["api"], e["line"]) for e in graph["externals"]] == [
        (e.function, e.kind, e.library, e.api, e.line) for e in facts.external_calls
    ]


def test_names_docs_languages_and_order(client, project):
    graph = graph_of(client, project)
    assert {f["path"]: f["language"] for f in graph["files"]} == {
        "app/core.py": "python", "app/main.py": "python", "tools/gen.py": "python", "web/a.ts": "typescript"
    }
    by_name = {f["name"]: f for f in graph["functions"]}
    assert by_name["run"]["doc"] == "Start it." and by_name["Bot.ask"]["doc"] == ""
    assert by_name["Bot.ask"]["kind"] == "method" and by_name["run"]["entry"]
    where = [(f["file"], f["line"]) for f in graph["functions"]]
    assert where == sorted(where)


def test_files_of_a_hidden_part_get_minus_one(client, project):
    before = graph_of(client, project)
    hidden = before["architecture"]["parts"][0]
    edits = {"edits": [{"op": "hide", "part": hidden["key"]}]}
    assert client.put(f"/api/imports/{project}/architecture/edits", json=edits).status_code == 200
    after = graph_of(client, project)
    parts = after["architecture"]["parts"]
    assert hidden["key"] not in {p["key"] for p in parts}
    for file in after["files"]:
        assert (file["part"] == -1) == (file["path"] in hidden["files"])
        assert file["part"] == -1 or file["path"] in parts[file["part"]]["files"]
    assert after["functions"] == before["functions"] and after["calls"] == before["calls"]


def test_two_requests_give_the_same_bytes(client, project):
    one, two = (client.get(f"/api/imports/{project}/graph").content for _ in range(2))
    assert one == two


def test_404_and_409(client, settings, project, tmp_path):
    assert client.get("/api/imports/imp_nope/graph").status_code == 404
    (tmp_path / "empty").mkdir()
    failed = start(client, tmp_path / "empty")
    assert client.get(f"/api/imports/{failed}/graph").status_code == 409
    with sqlite3.connect(settings.db_path) as db:
        db.execute("UPDATE imports SET project_facts = NULL WHERE id = ?", (project,))
    response = client.get(f"/api/imports/{project}/graph")
    assert response.status_code == 409 and "Import the project again" in response.json()["detail"]


def test_the_description_is_the_whole_first_sentence():
    assert first_sentence("Runs until it has\n    shut down. Then more.\n\nArgs: x") == "Runs until it has shut down."
    assert first_sentence("No full stop\n\nSecond paragraph.") == "No full stop"
    assert first_sentence("") == ""
    assert len(first_sentence("word " * 200)) <= 240
