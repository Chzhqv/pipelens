"""M7: the /api/imports routes. The LLM is faked or has no key, so nothing goes online."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from pipelens.importer.fetch import explain_git_error
from pipelens.importer.repo import ImportRecord, ImportRepo
from tests.importer.helpers import SUPPORT_BOT, write_project


def start(client, **body) -> str:
    response = client.post("/api/imports", json=body)
    assert response.status_code == 202, response.text
    return response.json()["import_id"]


def result_of(client, import_id: str) -> dict:
    # TestClient runs the background task before post() returns.
    response = client.get(f"/api/imports/{import_id}")
    assert response.status_code == 200
    return response.json()


def test_import_with_fake_llm_drops_made_up_id(client):
    async def llm(messages, model):
        ids = ["fn:support_bot.classify.classify_ticket", "fn:invented"]
        return json.dumps({"steps": [{"title": "Classify ticket", "description": "d", "fact_ids": ids}]})

    client.app.state.import_llm = llm
    done = result_of(client, start(client, path=str(SUPPORT_BOT)))

    assert set(done) == {"id", "status", "source", "warnings", "no_entry_points", "flow", "error"}
    assert (done["status"], done["error"], done["no_entry_points"], done["warnings"]) == ("done", None, False, [])
    assert done["source"] == str(SUPPORT_BOT)
    node = next(n for n in done["flow"]["nodes"] if n["label"] == "Classify ticket")
    assert "fn:invented" not in node["settings"]["fact_ids"]
    assert done["flow"]["meta"]["import_id"] == done["id"]


def test_import_without_key_gives_fallback_flow_that_validates(client):
    done = result_of(client, start(client, path=str(SUPPORT_BOT)))
    assert done["status"] == "done"
    assert "classify_ticket" in {n["label"] for n in done["flow"]["nodes"]}
    assert "OPENROUTER_API_KEY" in done["warnings"][0]
    assert client.post("/api/flows/validate", json=done["flow"]).json() == {"ok": True, "errors": []}


def test_failed_import_says_why(client, tmp_path):
    (tmp_path / "empty").mkdir()
    done = result_of(client, start(client, path=str(tmp_path / "empty")))
    assert (done["status"], done["flow"]) == ("failed", None)
    assert "No Python files" in done["error"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"path": "/tmp", "git_url": "https://example.com/r"},
        {"path": "/does/not/exist"},
        {"git_url": "/tmp"},
        {"path": "/tmp", "surprise": 1},
    ],
)
def test_bad_requests(client, body):
    assert client.post("/api/imports", json=body).status_code == 422


def test_unknown_import_is_404(client):
    assert client.get("/api/imports/imp_nope").status_code == 404
    assert client.get("/api/imports/imp_nope/source", params={"file": "a.py"}).status_code == 404


def test_source_lines(client):
    import_id = start(client, path=str(SUPPORT_BOT))
    url = f"/api/imports/{import_id}/source"
    got = client.get(url, params={"file": "support_bot/classify.py", "start": 10, "end": 11}).json()
    assert got == {
        "file": "support_bot/classify.py",
        "start": 10,
        "end": 11,
        "lines": [
            "def classify_ticket(text: str) -> str:",
            '    """Ask a model which category a ticket belongs to."""',
        ],
    }
    whole = client.get(url, params={"file": "support_bot/classify.py"}).json()
    assert whole["start"] == 1 and whole["end"] == len(whole["lines"]) == 26
    assert client.get(url, params={"file": "support_bot/classify.py", "end": 999}).json()["end"] == 26
    assert client.get(url, params={"file": "support_bot/classify.py", "start": 5, "end": 4}).status_code == 422
    assert client.get(url, params={"file": "support_bot/classify.py", "start": 0}).status_code == 422


def test_source_cannot_leave_the_project(client, tmp_path):
    secret = tmp_path / "secret.py"
    secret.write_text("PASSWORD = 'hunter2'\n")
    project = write_project(tmp_path / "project", {"app.py": "def main(): pass\n", ".env": "KEY=1\n"})
    (project / "link.py").symlink_to(secret)
    (project / "linkdir").symlink_to(tmp_path)
    sibling = write_project(tmp_path / "project-other", {"x.py": "y = 1\n"})
    import_id = start(client, path=str(project))
    url = f"/api/imports/{import_id}/source"

    attempts = [
        "../secret.py",
        "sub/../../secret.py",
        str(secret),  # absolute path
        "link.py",  # symlink to a file outside
        "linkdir/secret.py",  # through a symlinked folder
        f"../{sibling.name}/x.py",  # folder whose name starts like the project's
        ".env",  # inside, but not Python
        "app.py\x00.py",
    ]
    for file in attempts:
        response = client.get(url, params={"file": file})
        assert response.status_code == 400, (file, response.status_code, response.text)
        assert "hunter2" not in response.text
    assert client.get(url, params={"file": "missing.py"}).status_code == 404
    assert client.get(url, params={"file": "app.py"}).status_code == 200


def project_file(settings, import_id: str) -> dict:
    return json.loads((settings.imports_dir / import_id / "project.json").read_text())


def test_folder_import_writes_project_json(client, settings):
    import_id = start(client, path=str(SUPPORT_BOT))
    assert project_file(settings, import_id) == {"root": str(SUPPORT_BOT), "python_path": None}
    assert [p.name for p in (settings.imports_dir / import_id).iterdir()] == ["project.json"]


def test_project_json_keeps_the_python_path_as_given(client, settings, tmp_path):
    link = tmp_path / "python"
    link.symlink_to(sys.executable)  # like a venv's python: must not be resolved
    import_id = start(client, path=str(SUPPORT_BOT), python_path=str(link))
    assert project_file(settings, import_id)["python_path"] == str(link)


@pytest.mark.parametrize("python_path", ["python3", "/does/not/exist", "/tmp"])
def test_bad_python_path_is_refused(client, python_path):
    body = {"path": str(SUPPORT_BOT), "python_path": python_path}
    assert client.post("/api/imports", json=body).status_code == 422


def test_git_import_clones_into_src(client, settings, tmp_path):
    origin = write_project(tmp_path / "origin", {"app.py": "def main(): pass\n"})
    git = ["git", "-C", str(origin), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    for command in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        subprocess.run(git + command, check=True)

    import_id = start(client, git_url=f"file://{origin}")
    assert result_of(client, import_id)["status"] == "done"
    checkout = (settings.imports_dir / import_id / "src").resolve()
    assert Path(project_file(settings, import_id)["root"]) == checkout
    assert not (checkout / "project.json").exists()
    source = client.get(f"/api/imports/{import_id}/source", params={"file": "app.py"})
    assert source.json()["lines"] == ["def main(): pass"]
    outside = client.get(f"/api/imports/{import_id}/source", params={"file": "../project.json"})
    assert outside.status_code == 400


def test_unfinished_imports_are_failed_at_startup(request, settings):
    settings.ensure_dirs()
    repo = ImportRepo(settings.db_path)
    for status in ("pending", "parsing", "naming", "done", "failed"):
        record = ImportRecord(id=f"imp_{status}", status=status, source="s", project_root="/tmp")
        repo.create(record)

    client = request.getfixturevalue("client")  # starting the app runs the startup hook

    for status in ("pending", "parsing", "naming"):
        got = result_of(client, f"imp_{status}")
        assert (got["status"], got["error"]) == ("failed", "server restarted")
    for status in ("done", "failed"):
        got = result_of(client, f"imp_{status}")
        assert (got["status"], got["error"]) == (status, None)


# ---------------------------------------------------------------------------- readable errors (M9)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"path": "/does/not/exist"}, "Folder not found: /does/not/exist"),
        ({"path": str(SUPPORT_BOT / "pyproject.toml")}, "That is a file, not a folder"),
        ({"path": "https://github.com/a/b"}, "is a git URL, not a folder"),
        ({"git_url": "github.com/a/b"}, "is not a git URL"),
    ],
)
def test_bad_location_is_refused_with_a_plain_message(client, body, message):
    response = client.post("/api/imports", json=body)
    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_git_clone_failure_shows_in_the_import(client, tmp_path):
    done = result_of(client, start(client, git_url=f"file://{tmp_path}/no-such-repo"))
    assert done["status"] == "failed"
    assert done["error"].startswith("git clone failed. There is no repository at that URL. (git said: fatal:")


@pytest.mark.parametrize(
    ("stderr", "hint"),
    [
        ("fatal: could not read Username for 'https://github.com': terminal prompts disabled", "private or the URL"),
        ("fatal: unable to access 'https://nohost/x/': Could not resolve host: nohost", "Could not reach the server"),
        ("fatal: transport 'ext' not allowed", "not allowed. Use https"),
        ("Cloning into 'x'...\nfatal: repository 'https://me:s3cret@h/x/' not found", "There is no repository"),
        ("something odd", "git said: something odd"),
    ],
)
def test_git_errors_are_explained_without_passwords(stderr, hint):
    message = explain_git_error(stderr)
    assert hint in message
    assert "s3cret" not in message


def test_folder_without_python_files_says_so(client, tmp_path):
    write_project(tmp_path / "docs", {"readme.md": "hi"})
    done = result_of(client, start(client, path=str(tmp_path / "docs")))
    assert done["status"] == "failed"
    assert done["error"].startswith(f"No Python files found in {tmp_path / 'docs'}.")


def test_model_error_during_naming_shows_as_a_warning(client):
    async def llm(messages, model):
        raise RuntimeError("AuthenticationError: nope")

    client.app.state.import_llm = llm
    done = result_of(client, start(client, path=str(SUPPORT_BOT)))
    assert done["status"] == "done"
    assert done["warnings"] == [
        "Steps are named after their functions, because the API key was rejected; check OPENROUTER_API_KEY."
    ]
    assert done["flow"]["nodes"]


def test_project_with_nothing_to_map_says_so(client, tmp_path):
    write_project(tmp_path / "p", {"settings.py": "DEBUG = True\n", "broken.py": "def (:\n"})
    done = result_of(client, start(client, path=str(tmp_path / "p")))
    assert (done["status"], done["flow"]["nodes"]) == ("done", [])
    assert done["warnings"][0].startswith("broken.py:1: Syntax error")
    assert done["warnings"][-1].startswith("Nothing to show: no functions or API calls were found in 2 Python")
