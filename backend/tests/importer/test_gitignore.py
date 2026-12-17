"""The project's own .gitignore files: the same answers as git, and what an import leaves out."""

import json
import os
import random
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from pipelens.importer import fetch
from pipelens.importer.fetch import FetchError, fetch_project, list_source_files
from pipelens.importer.gitignore import MAX_BYTES, GitIgnore, parse_rules
from pipelens.recording.offsets import build_table
from tests.importer.helpers import write_project

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def my_answers(root: Path) -> dict[str, bool]:
    """{path: ignored} for everything in the folder. What is inside an ignored folder is ignored."""
    rules = GitIgnore(root)
    answers: dict[str, bool] = {}

    def visit(folder: str, ignored: bool) -> None:
        if not ignored:
            rules.enter(folder)
        for path in sorted((root / folder).iterdir()):
            if path.name == ".git":
                continue
            rel = path.relative_to(root).as_posix()
            answers[rel] = ignored or rules.ignores(rel, path.is_dir())
            if path.is_dir():
                visit(rel, answers[rel])

    visit("", False)
    return answers


def git_answers(root: Path, paths: list[str]) -> set[str]:
    """The paths git ignores, without any settings of the user."""
    env = {"PATH": os.environ["PATH"], "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    subprocess.run(["git", "init", "-q", str(root)], check=True, env=env)
    result = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "-z", "--stdin"],
        input="\0".join(paths).encode(), capture_output=True, env=env,
    )
    assert result.returncode in (0, 1), result.stderr
    return set(result.stdout.decode().split("\0")) - {""}


def assert_same_as_git(root: Path) -> set[str]:
    mine = my_answers(root)
    theirs = git_answers(root, list(mine))
    assert {path for path, ignored in mine.items() if ignored} == theirs
    return theirs


@needs_git
def test_a_made_up_repository_gives_the_same_answers_as_git(tmp_path):
    files = [
        "app.py", "debug.log", "keep.log", "data/a.py", "data/keep.py", "src/data/b.py", "src/app.py",
        "src/gen/one.py", "src/gen/keep.py", "src/deep/er/gen/two.py", "docs/a/b/c.py", "docs/c.py", "only_root.py",
        "src/only_root.py", "x1.py", "x2.py", "x9.py", "#hash.py", "!bang.py", "two words.py", "build_me/a.py",
        "src/build_me", "cache/a.py", "cache/b/c.py", "é.py", "star*.py", "starry.py", "nested/keep.log",
        "nested/secret.py", "nested/in/secret.py", "nested/cache/d.py", "space ", "end",
    ]
    root = write_project(tmp_path / "p", {name: "" for name in files})
    (root / ".gitignore").write_bytes(
        b"\xef\xbb\xbf*.log\n# a comment\n\n!keep.log\r\ndata/\n!data/keep.py\n/only_root.py\nsrc/gen/*\n!src/gen/keep.py\n"
        b"docs/**/c.py\nx[1-3].py\n!x[!1].py\n\\#hash.py\n\\!bang.py\ntwo words.py   \nbuild_me/\ncache/**\n?.py\n"
        b"star\\*.py\nspace\\ \n**/er/gen\n[unclosed\nend\\\n"
    )
    (root / "nested" / ".gitignore").write_text("keep.log\n/secret.py\n!cache\n")

    ignored = assert_same_as_git(root)
    assert {"debug.log", "data", "data/keep.py", "nested/keep.log", "x1.py", "src/deep/er/gen/two.py"} <= ignored
    assert not {"keep.log", "src/gen/keep.py", "src/only_root.py", "src/build_me", "nested/in/secret.py"} & ignored


NAMES = ["a", "b", "ab", "foo", "foobar", "a.py", "foo.py", "x y", "é", "a]b", "a-b", "[a]", "#a", "!a", "a*b", "a\\b", "sp "]
PIECES = [
    "a", "b", "foo", "bar", ".py", "*", "*", "**", "***", "?", "[ab]", "[!a]", "[^b]", "[a-c]", "[]a]", "[[:alpha:]]", "[a/b]",
    "[", "]", "\\", "\\*", "\\ ", " ", "-", "é", "/", "/", "**/", "/**", "/**/", "#", "!", "[a-", "[\\]a]", "[[:no:]]", "\r",
]


@needs_git
@pytest.mark.parametrize("seed", range(25))
def test_random_patterns_give_the_same_answers_as_git(tmp_path, seed):
    pick = random.Random(seed)
    folders = [tmp_path / "p"]
    folders[0].mkdir()
    for _ in range(8):
        folder = pick.choice(folders) / pick.choice(NAMES)
        if not folder.exists():
            folder.mkdir()
            folders.append(folder)
    for folder in folders:
        for name in pick.sample(NAMES, 6):
            if not (folder / name).exists():
                (folder / name).touch()
        if folder == folders[0] or pick.random() < 0.3:
            lines = [
                pick.choice(["", "", "!", "/"]) + "".join(pick.choices(PIECES, k=pick.randint(1, 5))) + pick.choice(["", "", "/", " "])
                for _ in range(6)
            ]
            (folder / ".gitignore").write_text("\n".join(lines + [pick.choice(NAMES)]), newline="")
    assert_same_as_git(folders[0])


def test_a_pattern_with_many_stars_is_not_slow():
    rules = parse_rules(b"*a" * 40 + b"*b\n" + b"**/a*/" * 40 + b"b\n")
    started = time.perf_counter()
    assert not any(rule.regex.match(b"a" * 250) or rule.regex.match(b"a/" * 1000 + b"c") for rule in rules)
    assert time.perf_counter() - started < 2


# --------------------------------------------------------------------------- what an import leaves out


def test_an_import_leaves_out_ignored_files_and_says_so(tmp_path, monkeypatch):
    project = write_project(
        tmp_path / "p",
        {
            ".gitignore": "data/\nout_*/\nlocal.py\n*.txt\n",
            "app.py": "", "local.py": "", "notes.txt": "", "pkg/mod.py": "", "pkg/gen.py": "", "pkg/.gitignore": "gen.py\n",
            "data/clone/a.py": "", "data/clone/deeper/b.py": "", "out_1/x.py": "", "out_1/y.ts": "", "out_2/readme.txt": "",
        },
    )
    opened = []
    real = os.scandir
    monkeypatch.setattr(os, "scandir", lambda path=".": opened.append(Path(path)) or real(path))

    fetched = fetch_project(str(project), tmp_path / "imports", "imp_1")
    assert fetched.files == ["app.py", "pkg/mod.py"]
    assert [(w.code, w.file) for w in fetched.warnings] == [("file_skipped", None)]
    assert fetched.warnings[0].message == (
        "Left out because the project's .gitignore ignores them: 2 folders and 2 source files. "
        "Folders: out_1/ (2 source files inside), data/ (1 folder inside). Only the top level of these folders was "
        "looked at, so they may hold more. To read one of them, import that folder by itself."
    )
    assert project / "data" in opened
    assert project / "data" / "clone" not in opened  # looked at from the outside, never walked


def test_only_the_biggest_folders_are_named(tmp_path):
    files = {f"gen{n}/{m}.py": "" for n in range(1, 8) for m in range(n)}
    project = write_project(tmp_path / "p", {"app.py": "", ".gitignore": "gen*/\n"} | files)
    [warning] = list_source_files(project)[1]
    assert "gen7/ (7 source files inside), gen6/" in warning.message
    assert "gen3/ (3 source files inside), and 2 more." in warning.message


def test_a_gitignore_above_the_folder_does_not_count(tmp_path):
    write_project(tmp_path, {".gitignore": "*\n", "p/app.py": ""})
    assert list_source_files(tmp_path / "p") == (["app.py"], [])


def test_the_limits_count_only_what_is_left(tmp_path, monkeypatch):
    project = write_project(tmp_path / "p", {"app.py": "", ".gitignore": "gen/\nbig.py\n", "gen/a.py": "", "big.py": "x = 1\n" * 99})
    monkeypatch.setattr(fetch, "MAX_FILES", 1)
    monkeypatch.setattr(fetch, "MAX_TOTAL_BYTES", 10)
    assert list_source_files(project)[0] == ["app.py"]


def test_ignored_test_files_stay_silent_unless_tests_are_read(tmp_path):
    project = write_project(tmp_path / "p", {"app.py": "", ".gitignore": "*.spec.ts\n", "a.spec.ts": ""})
    assert list_source_files(project) == (["app.py"], [])
    [warning] = list_source_files(project, include_tests=True)[1]
    assert warning.message == "Left out because the project's .gitignore ignores them: 1 source file."


def test_when_everything_is_ignored_the_error_says_why(tmp_path):
    project = write_project(tmp_path / "p", {"app.py": "", ".gitignore": "*\n"})
    with pytest.raises(FetchError, match="No source files found.*gitignore ignores them: 1 source file"):
        fetch_project(str(project), tmp_path / "imports", "imp_1")


@pytest.mark.parametrize("kind", ["symlink", "large", "folder"])
def test_a_gitignore_that_is_not_read_gives_a_warning_at_most(tmp_path, kind):
    project = write_project(tmp_path / "p", {"app.py": ""})
    path = project / ".gitignore"
    if kind == "symlink":
        path.symlink_to(write_project(tmp_path, {"rules": "*\n"}) / "rules")
    elif kind == "large":
        path.write_text("*\n" + "#" * MAX_BYTES)
    else:
        path.mkdir()
    files, warnings = list_source_files(project)
    assert files == ["app.py"]
    assert [w.file for w in warnings] == [".gitignore"]
    assert "was not read, because it is" in warnings[0].message


def test_bad_patterns_never_stop_an_import(tmp_path):
    project = write_project(tmp_path / "p", {"app.py": "", "gone.py": ""})
    (project / ".gitignore").write_bytes(b"[\n\\\n[z-a]\n[[:nope:]]\n!\n/\n//\n\xff\xfe\x00\n" + b"(" * 5000 + b"\ngone.py\n")
    assert list_source_files(project)[0] == ["app.py"]


def test_symlinks_are_still_not_followed(tmp_path):
    write_project(tmp_path, {"outside/secret.py": ""})
    project = write_project(tmp_path / "p", {"app.py": "", ".gitignore": "linked\n"})
    (project / "linked").symlink_to(tmp_path / "outside")
    (project / "other").symlink_to(tmp_path / "outside")
    assert list_source_files(project) == (["app.py"], [])


@needs_git
def test_a_clone_keeps_committed_files_that_a_rule_matches(tmp_path):
    origin = write_project(tmp_path / "origin", {"app.js": "function a() {}\n", ".gitignore": "gen.js\n", "gen.js": "function b() {}\n"})
    git = ["git", "-C", str(origin), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    for command in (["init", "-q"], ["add", "-f", "."], ["commit", "-qm", "x"]):
        subprocess.run(git + command, check=True)

    cloned = fetch_project(f"file://{origin}", tmp_path / "imports", "imp_1")
    assert (cloned.files, cloned.warnings) == (["app.js", "gen.js"], [])
    fetch.write_project_file(tmp_path / "imports" / "imp_1", cloned.import_root, None)
    assert set(build_table(cloned.root, (".js",)).files) == {"app.js", "gen.js"}  # a recording reads it again


def test_a_project_json_of_another_tool_does_not_switch_the_rules_off(tmp_path):
    project = write_project(tmp_path / "p", {"project.json": json.dumps({"root": "src"}), "src/app.py": "", "src/gen.py": "", "src/.gitignore": "gen.py\n"})
    assert fetch_project(str(project / "src"), tmp_path / "imports", "imp_1").files == ["app.py"]
