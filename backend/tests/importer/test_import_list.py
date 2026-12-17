"""GET /api/imports: the list of projects, quick with many large imports, also on an older database."""

import sqlite3

import pytest

from pipelens.api.imports import shown_source, source_name
from pipelens.importer.repo import ImportRepo
from tests.architecture.test_api import TS, start

FIELDS = {
    "id", "name", "source", "status", "created_at", "error", "has_graph", "functions", "files", "languages", "recordings",
}


def listed(client) -> list[dict]:
    response = client.get("/api/imports")
    assert response.status_code == 200, response.text
    return response.json()


def make_old(db_path) -> None:
    """The shape of a database from before the list: no summaries and no index."""
    with sqlite3.connect(db_path) as db:
        db.execute("DROP INDEX imports_list")
        db.execute("ALTER TABLE imports DROP COLUMN summary")


def test_no_imports(client):
    assert listed(client) == []


def test_newest_first_with_counts(client, tmp_path):
    first = start(client, TS)
    (tmp_path / "empty").mkdir()
    failed = start(client, tmp_path / "empty")
    items = listed(client)
    assert [i["id"] for i in items] == [failed, first] and all(set(i) == FIELDS for i in items)
    bad, good = items
    assert bad["status"] == "failed" and bad["error"] and bad["created_at"]
    assert (bad["has_graph"], bad["functions"], bad["files"], bad["languages"]) == (False, 0, 0, [])
    graph = client.get(f"/api/imports/{first}/graph").json()
    assert good["name"] == "support_bot_ts" and good["status"] == "done" and good["has_graph"] and good["error"] is None
    assert (good["functions"], good["files"]) == (len(graph["functions"]), len(graph["files"]))
    assert good["languages"] == sorted({f["language"] for f in graph["files"]})


def test_an_old_database_gets_its_summaries_once(client, settings):
    import_id, before_facts = start(client, TS), start(client, TS)
    with sqlite3.connect(settings.db_path) as db:
        db.execute("UPDATE imports SET project_facts = NULL WHERE id = ?", (before_facts,))
    new = {i["id"]: i for i in listed(client)}[import_id]
    make_old(settings.db_path)
    items = {i["id"]: i for i in listed(client)}
    assert items[import_id] == new
    assert items[before_facts]["has_graph"] is False and items[before_facts]["functions"] == 0
    with sqlite3.connect(settings.db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM imports WHERE summary IS NULL").fetchone() == (0,)
    assert client.get(f"/api/imports/{import_id}/graph").status_code == 200


def test_imports_of_the_same_time_are_listed_by_rowid(client, settings):
    ids = [start(client, TS) for _ in range(3)]
    with sqlite3.connect(settings.db_path) as db:
        db.execute("UPDATE imports SET created_at = 't'")
    assert [i["id"] for i in listed(client)] == ids[::-1]


def test_the_list_never_reads_the_stored_flows_and_facts(tmp_path):
    ImportRepo(tmp_path / "a.db")
    with sqlite3.connect(tmp_path / "a.db") as db:
        plan = db.execute(
            "EXPLAIN QUERY PLAN SELECT id, status, source, error, created_at, summary FROM imports"
            " ORDER BY created_at DESC, rowid DESC"
        ).fetchall()
    assert plan[0][3] == "SCAN imports USING COVERING INDEX imports_list"


def test_recordings_are_counted_when_their_file_is_there(client, settings):
    import_id, other = start(client, TS), start(client, TS)
    with sqlite3.connect(settings.db_path) as db:
        for name in ("rec_a", "rec_b", "rec_gone"):
            db.execute("INSERT INTO recordings VALUES (?, ?, 'done', 't', '{}')", (name, import_id))
    for name in ("rec_a", "rec_b"):
        (settings.recordings_dir / f"{name}.json").write_text("{}")
    assert {i["id"]: i["recordings"] for i in listed(client)} == {import_id: 2, other: 0}


@pytest.mark.parametrize(
    "source, name",
    [
        ("/code/my_app", "my_app"),
        ("/code/odd.git", "odd.git"),
        ("/", "/"),
        ("https://example.com/owner/repo.git", "repo"),
        ("https://example.com/owner/repo/", "repo"),
        ("git@example.com:owner/repo.git", "repo"),
        ("git@example.com:repo.git", "repo"),
    ],
)
def test_source_name(source, name):
    assert source_name(source) == name


FAKE = "not-a-" + "password"


@pytest.mark.parametrize(
    "source, shown",
    [
        (f"https://someone:{FAKE}@example.com/owner/repo.git", "https://example.com/owner/repo.git"),
        (f"https://{FAKE}@example.com/owner/repo.git", "https://example.com/owner/repo.git"),
        (f"https://someone:a@{FAKE}@example.com:8443/repo", "https://example.com:8443/repo"),
        (f"ssh://git:{FAKE}@example.com/repo.git", "ssh://git@example.com/repo.git"),
        ("ssh://git@example.com/repo.git", "ssh://git@example.com/repo.git"),
        ("git@example.com:owner/repo.git", "git@example.com:owner/repo.git"),
        ("https://example.com/owner/repo@v1", "https://example.com/owner/repo@v1"),
        ("/code/a@b", "/code/a@b"),
    ],
)
def test_shown_source(source, shown):
    assert shown_source(source) == shown


def test_a_password_in_a_git_url_does_not_come_back_out(client, settings):
    import_id, typed = start(client, TS), f"https://someone:{FAKE}@example.com/owner/repo.git"
    with sqlite3.connect(settings.db_path) as db:
        db.execute("UPDATE imports SET source = ? WHERE id = ?", (typed, import_id))
    answers = [client.get(f"/api/imports{path}") for path in ("", f"/{import_id}", f"/{import_id}/graph")]
    for answer in answers:
        assert answer.status_code == 200 and FAKE not in answer.text and "someone" not in answer.text
    for body in (answers[0].json()[0], answers[1].json(), answers[2].json()):
        assert body["source"] == "https://example.com/owner/repo.git"
    assert ImportRepo(settings.db_path).get(import_id).source == typed  # the stored value stays
