"""The folder rule, on made-up layouts: it must work without knowing the project."""

import pytest

from pipelens.architecture.folders import MAX_PARTS, MIN_PARTS, Seed, _name_apart, file_kind, folder_parts


def layout(folders: dict[str, int], files_each: int = 2) -> tuple[list[str], dict[str, int]]:
    """{folder: functions} -> files and the function count of each file."""
    files, per_file = [], {}
    for folder, functions in folders.items():
        for number in range(files_each):
            path = f"{folder}/f{number}.ts" if folder else f"f{number}.ts"
            files.append(path)
            per_file[path] = functions // files_each
    return files, per_file


def code(seeds):
    return [s for s in seeds if s.kind == "code"]


def test_opens_the_biggest_folder_until_there_are_enough_parts():
    files, per_file = layout({f"src/{name}": 40 for name in "abcdefghij"} | {"src/zz": 4})
    seeds = code(folder_parts("p", files, per_file))
    assert MIN_PARTS <= len(seeds) <= MAX_PARTS
    assert {s.key for s in seeds} >= {f"dir:src/{name}" for name in "abcdefghij"}
    assert "dir:src/zz" not in {s.key for s in seeds}  # too small: it stays with the leftovers
    assert sorted(f for s in seeds for f in s.files) == sorted(files)  # every file in exactly one part


def test_never_more_than_the_maximum_and_small_ones_are_grouped():
    files, per_file = layout({f"pkg/m{n:02}": 20 for n in range(40)})
    seeds = code(folder_parts("p", files, per_file))
    assert len(seeds) <= MAX_PARTS
    assert any(s.rest for s in seeds)
    assert sorted(f for s in seeds for f in s.files) == sorted(files)


def test_stops_opening_once_there_are_enough():
    folders = {f"src/{name}": 100 for name in "abcdefgh"}
    folders["src/a/deep"] = 50
    files, per_file = layout(folders)
    keys = {s.key for s in code(folder_parts("p", files, per_file))}
    assert "dir:src/a" in keys and "dir:src/a/deep" not in keys


def test_a_small_project_gives_what_it_has():
    files, per_file = layout({"": 2}, files_each=1)
    seeds = folder_parts("tiny", files, per_file)
    assert [(s.key, s.name) for s in seeds] == [("dir:.", "tiny")]


def test_tests_and_tooling_are_parts_of_their_own_kind():
    files = ["src/a.py", "src/b.py", "tests/test_a.py", "scripts/build.py", "src/a.test.ts", "vite.config.ts", "docs/conf.py"]
    seeds = folder_parts("p", files, {f: 3 for f in files})
    kinds = {s.key: s.kind for s in seeds}
    assert (kinds["tests"], kinds["tooling"]) == ("tests", "tooling")
    assert {k for k, kind in kinds.items() if kind == "code"} <= {"dir:.", "dir:src", "file:src/a.py", "file:src/b.py"}
    by_key = {s.key: s.files for s in seeds}
    assert by_key["tests"] == ["src/a.test.ts", "tests/test_a.py"]
    assert by_key["tooling"] == ["docs/conf.py", "scripts/build.py", "vite.config.ts"]


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("src/agent/tools/shell.ts", "code"),  # an app's own tools folder is code
        ("tools/gen.py", "tooling"),
        ("packages/a/scripts/x.js", "tooling"),
        ("src/foo/__tests__/a.ts", "tests"),
        ("pkg/test_models.py", "tests"),
        ("pkg/models_test.go", "tests"),
        ("src/service.spec.ts", "tests"),
        ("src/service.ts", "code"),
        ("docs/index.py", "tooling"),
    ],
)
def test_file_kind(path, kind):
    assert file_kind(path) == kind


def test_a_project_that_is_all_tooling_is_still_shown():
    files = ["scripts/a.py", "scripts/b.py"]
    seeds = folder_parts("p", files, {f: 2 for f in files})
    assert {s.kind for s in seeds} == {"code"}


def test_same_folders_give_same_keys_when_counts_change_a_little():
    folders = {f"src/{name}": 40 for name in "abcdefghij"}
    before = {s.key for s in folder_parts("p", *layout(folders))}
    folders["src/c"] = 44
    folders["src/zz"] = 6
    after = {s.key for s in folder_parts("p", *layout(folders))}
    assert before <= after | {"dir:src"} and "dir:src/c" in after


def test_two_folders_with_one_name_get_more_of_their_path():
    seeds = [Seed("dir:a/core", "a/core", "code", ["a/core/x.ts"]), Seed("dir:b/core", "b/core", "code", ["b/core/y.ts"]),
             Seed("dir:c", "c", "code", ["c/z.ts"]), Seed("dir:c/rest", "c", "code", ["c/w.ts"], rest=True)]
    names = [s.name for s in _name_apart(seeds, "p")]
    assert names == ["a/core", "b/core", "c", "c (other)"]
