"""The architecture routes: read, edit, keep edits over a re-import, undo, and old imports."""

import sqlite3

import pytest

from pipelens.importer.repo import ImportRepo
from tests.importer.helpers import REPO_ROOT, write_project

TS = REPO_ROOT / "samples" / "support_bot_ts"


def start(client, path) -> str:
    response = client.post("/api/imports", json={"path": str(path)})
    assert response.status_code == 202, response.text
    return response.json()["import_id"]


def test_get_architecture(client):
    import_id = start(client, TS)
    response = client.get(f"/api/imports/{import_id}/architecture")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"project", "parts", "links", "externals", "coverage", "hidden_parts", "edits", "edits_unmatched"}
    assert body["project"] == "support_bot_ts" and body["edits"] == []
    assert body["links"] and body["links"][0]["evidence"][0]["line"] >= 1
    coverage = body["coverage"]
    assert coverage["calls"] == coverage["calls_linked"] + coverage["calls_outside"] + coverage["calls_untraced"]


def test_edits_are_stored_applied_and_survive_a_new_import(client):
    first = start(client, TS)
    key = client.get(f"/api/imports/{first}/architecture").json()["parts"][0]["key"]
    edits = [{"op": "rename", "part": key, "name": "My name"}, {"op": "hide", "part": "dir:nope"}]
    put = client.put(f"/api/imports/{first}/architecture/edits", json={"edits": edits})
    assert put.status_code == 200, put.text
    assert put.json()["parts"][0]["name"] == "My name"
    assert [u["index"] for u in put.json()["edits_unmatched"]] == [1]

    second = start(client, TS)  # the same project imported again
    again = client.get(f"/api/imports/{second}/architecture").json()
    assert again["parts"][0]["name"] == "My name" and again["edits"] == edits
    assert [u["index"] for u in again["edits_unmatched"]] == [1]

    undone = client.delete(f"/api/imports/{second}/architecture/edits")
    assert undone.status_code == 200 and undone.json()["edits"] == []
    assert client.get(f"/api/imports/{first}/architecture").json()["parts"][0]["name"] != "My name"


def test_edits_of_one_project_do_not_touch_another(client, tmp_path):
    other = write_project(tmp_path / "other", {"a.py": "def f():\n    return 1\n"})
    one, two = start(client, TS), start(client, other)
    key = client.get(f"/api/imports/{one}/architecture").json()["parts"][0]["key"]
    client.put(f"/api/imports/{one}/architecture/edits", json={"edits": [{"op": "hide", "part": key}]})
    assert client.get(f"/api/imports/{two}/architecture").json()["edits"] == []


@pytest.mark.parametrize(
    "body",
    [{}, {"edits": [{"op": "nope"}]}, {"edits": [{"op": "rename", "part": "x", "name": "n"}], "x": 1}, {"edits": "no"}],
)
def test_bad_edits_are_422(client, body):
    import_id = start(client, TS)
    assert client.put(f"/api/imports/{import_id}/architecture/edits", json=body).status_code == 422


def test_unknown_import_is_404(client):
    assert client.get("/api/imports/imp_nope/architecture").status_code == 404
    assert client.put("/api/imports/imp_nope/architecture/edits", json={"edits": []}).status_code == 404
    assert client.delete("/api/imports/imp_nope/architecture/edits").status_code == 404


def test_an_import_from_before_whole_project_facts_says_so(client, settings):
    import_id = start(client, TS)
    with sqlite3.connect(settings.db_path) as db:  # what an old database holds: no whole-project facts
        db.execute("UPDATE imports SET project_facts = NULL WHERE id = ?", (import_id,))
    response = client.get(f"/api/imports/{import_id}/architecture")
    assert response.status_code == 409 and "Import the project again" in response.json()["detail"]
    assert client.get(f"/api/imports/{import_id}").status_code == 200  # the map itself still opens


def test_a_database_without_the_column_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE imports (id TEXT PRIMARY KEY, status TEXT NOT NULL, source TEXT NOT NULL, project_root TEXT NOT NULL,"
            " include_snippets INTEGER NOT NULL DEFAULT 0, python_path TEXT, warnings TEXT NOT NULL DEFAULT '[]',"
            " no_entry_points INTEGER NOT NULL DEFAULT 0, flow TEXT, facts TEXT, error TEXT, created_at TEXT NOT NULL)"
        )
        db.execute("INSERT INTO imports (id, status, source, project_root, created_at) VALUES ('imp_old','done','s','r','t')")
    repo = ImportRepo(path)
    assert repo.get_project_facts("imp_old") is None and repo.get("imp_old") is not None


def test_a_failed_import_has_no_architecture(client, tmp_path):
    (tmp_path / "empty").mkdir()
    import_id = start(client, tmp_path / "empty")
    assert client.get(f"/api/imports/{import_id}/architecture").status_code == 409
