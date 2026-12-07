"""M6: which files are read, size limits, and git clone."""

import subprocess

import pytest

from pipelens.importer import fetch
from pipelens.importer.fetch import FetchError, fetch_project, is_git_url
from tests.importer.helpers import write_project


def test_skips_tool_folders_tests_and_symlinks(tmp_path):
    names = ["app.py", "tests/test_app.py", ".venv/lib/x.py", "node_modules/y.py", "build/z.py", "notes.txt"]
    project = write_project(tmp_path / "p", {name: "" for name in names})
    (tmp_path / "outside.py").write_text("secret = 1\n")
    (project / "link.py").symlink_to(tmp_path / "outside.py")

    fetched = fetch_project(str(project), tmp_path / "imports", "imp_1")
    assert fetched.files == ["app.py"]
    assert [w.file for w in fetched.warnings] == ["link.py"]
    with_tests = fetch_project(str(project), tmp_path / "imports", "imp_2", include_tests=True)
    assert with_tests.files == ["app.py", "tests/test_app.py"]


@pytest.mark.parametrize(("limit", "value"), [("MAX_FILES", 1), ("MAX_TOTAL_BYTES", 3)])
def test_limits(tmp_path, monkeypatch, limit, value):
    project = write_project(tmp_path / "p", {"a.py": "x = 1\n", "b.py": "y = 2\n"})
    monkeypatch.setattr(fetch, limit, value)
    with pytest.raises(FetchError, match="too big"):
        fetch_project(str(project), tmp_path / "imports", "imp_1")


@pytest.mark.parametrize("source", ["/does/not/exist", "ext::sh -c id", "-oProxyCommand=x@host:repo"])
def test_bad_sources_are_refused(tmp_path, source):
    with pytest.raises(FetchError):
        fetch_project(source, tmp_path / "imports", "imp_1")


def test_url_detection():
    assert is_git_url("https://github.com/a/b")
    assert is_git_url("git@github.com:a/b.git")
    assert not is_git_url("/home/me/project")
    assert not is_git_url("samples/support_bot")


def test_clones_git_url_into_imports_dir(tmp_path):
    origin = write_project(tmp_path / "origin", {"app.py": "def main(): pass\n"})
    git = ["git", "-C", str(origin), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    for command in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        subprocess.run(git + command, check=True)

    fetched = fetch_project(f"file://{origin}", tmp_path / "imports", "imp_1")
    assert fetched.root == (tmp_path / "imports" / "imp_1").resolve()
    assert fetched.name == "origin"
    assert fetched.files == ["app.py"]
