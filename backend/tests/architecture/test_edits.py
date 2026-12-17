"""The person's edits: each kind, in order, unmatched ones reported, and what a changed import does to them."""

import pytest
from pydantic import TypeAdapter, ValidationError

from pipelens.architecture.build import build_architecture
from pipelens.architecture.edits import project_key
from pipelens.architecture.models import Edit, EditList
from pipelens.importer.facts import FunctionFact, ProjectFacts

EDITS = TypeAdapter(list[Edit])


def facts_with(folders: dict[str, int], project: str = "demo") -> ProjectFacts:
    """A project with two files in each folder; `folders` gives the functions of a folder."""
    files, functions = [], []
    for folder, count in folders.items():
        for number in range(2):
            file = f"{folder}/m{number}.ts"
            files.append(file)
            for n in range(count // 2):
                functions.append(
                    FunctionFact(id=f"fn:ts:{file}:f{n}", module=file, qualname=f"f{n}", name=f"f{n}", file=file, line=n + 1, end_line=n + 1)
                )
    return ProjectFacts(
        project=project, files=sorted(files), modules=[], classes=[], functions=functions, external_calls=[],
        edges=[], roots=[], reachable=[], file_imports=[],
    )


BIG = {f"src/{name}": 40 for name in "abcdefghij"} | {"src/tiny": 4}


def edits(*raw: dict):
    return EDITS.validate_python(list(raw))


def part(architecture, key):
    return next(p for p in architecture.parts if p.key == key)


def test_rename_and_summary_win_over_the_made_up_ones():
    out = build_architecture(facts_with(BIG), edits(
        {"op": "rename", "part": "dir:src/a", "name": "Alpha"},
        {"op": "summary", "part": "dir:src/a", "summary": "Handles alpha."},
    ))
    assert (part(out, "dir:src/a").name, part(out, "dir:src/a").summary) == ("Alpha", "Handles alpha.")
    assert out.edits_unmatched == []


def test_move_a_file_and_a_folder_and_into_a_new_part():
    out = build_architecture(facts_with(BIG), edits(
        {"op": "move", "path": "src/tiny/m0.ts", "to": "dir:src/a"},
        {"op": "move", "path": "src/b", "to_new": "Bee Part"},
        {"op": "move", "path": "src/c/m0.ts", "to_new": "Bee Part"},
    ))
    assert "src/tiny/m0.ts" in part(out, "dir:src/a").files
    bee = part(out, "human:bee-part")
    assert bee.origin == "human" and bee.files == ["src/b/m0.ts", "src/b/m1.ts", "src/c/m0.ts"]
    assert "dir:src/b" not in {p.key for p in out.parts}  # emptied, so gone
    assert out.edits_unmatched == []


def test_merge_hide_and_order():
    out = build_architecture(facts_with(BIG), edits(
        {"op": "merge", "parts": ["dir:src/a", "dir:src/b"], "into": "dir:src/a"},
        {"op": "hide", "part": "dir:src/c"},
        {"op": "rename", "part": "dir:src/b", "name": "late"},  # b was merged away by the first edit
    ))
    keys = {p.key for p in out.parts}
    assert "dir:src/b" not in keys and "dir:src/c" not in keys
    assert len(part(out, "dir:src/a").files) == 4
    assert [(h.key, h.name) for h in out.hidden_parts] == [("dir:src/c", "c")]
    assert [u.index for u in out.edits_unmatched] == [2]
    assert "merged into 'dir:src/a'" in out.edits_unmatched[0].reason


def test_hidden_parts_leave_no_links():
    facts = facts_with(BIG)
    facts.file_imports = [__import__("pipelens.importer.facts", fromlist=["FileImport"]).FileImport(file="src/a/m0.ts", target="src/b/m0.ts", line=1, text="./b")]
    shown = build_architecture(facts)
    assert [(l.source, l.target) for l in shown.links] == [("dir:src/a", "dir:src/b")]
    hidden = build_architecture(facts, edits({"op": "hide", "part": "dir:src/b"}))
    assert hidden.links == []


@pytest.mark.parametrize(
    "raw",
    [
        {"op": "rename", "part": "dir:nope", "name": "x"},
        {"op": "summary", "part": "dir:nope", "summary": "x"},
        {"op": "hide", "part": "dir:nope"},
        {"op": "move", "path": "src/nothing", "to": "dir:src/a"},
        {"op": "move", "path": "src/a", "to": "dir:nope"},
        {"op": "merge", "parts": ["dir:src/a", "dir:nope"], "into": "dir:src/a"},
    ],
)
def test_an_edit_that_matches_nothing_is_reported_not_dropped(raw):
    out = build_architecture(facts_with(BIG), edits(raw))
    assert len(out.edits_unmatched) == 1 and out.edits_unmatched[0].reason
    assert out.edits == edits(raw)
    assert out.parts == build_architecture(facts_with(BIG)).parts  # and nothing else changed


def test_a_merge_with_a_missing_part_changes_nothing():
    out = build_architecture(facts_with(BIG), edits({"op": "merge", "parts": ["dir:src/a", "dir:nope"], "into": "dir:src/a"}))
    assert part(out, "dir:src/a").counts.files == 2


def test_edits_survive_a_new_import_with_changed_code():
    mine = edits({"op": "rename", "part": "dir:src/a", "name": "Alpha"}, {"op": "hide", "part": "dir:src/b"})
    changed = dict(BIG, **{"src/a": 44, "src/k": 6})
    out = build_architecture(facts_with(changed), mine)
    assert part(out, "dir:src/a").name == "Alpha" and [h.key for h in out.hidden_parts] == ["dir:src/b"]
    assert out.edits_unmatched == []


def test_an_edit_on_a_folder_opened_later_lands_on_what_is_left_of_it():
    """Before: dir:src is one part. After: it is opened, and 'dir:src' holds only its loose files."""
    before_folders = {"src": 30, **{f"p{n}": 30 for n in range(7)}}
    mine = edits({"op": "rename", "part": "dir:src", "name": "Core"})
    before = build_architecture(facts_with(before_folders), mine)
    assert part(before, "dir:src").name == "Core" and part(before, "dir:src").counts.files == 2

    after_facts = facts_with({"src/a": 60, "src/b": 60, "src/c": 60, "src/d": 60, "src/e": 60, "src/f": 60, "src/g": 60, "app": 60})
    after_facts.files.append("src/loose.ts")
    after = build_architecture(after_facts, mine)
    assert part(after, "dir:src").files == ["src/loose.ts"]
    assert part(after, "dir:src").name == "Core" and after.edits_unmatched == []
    assert part(after, "dir:src/a").name == "a"  # opened parts get their own folder name


def test_the_same_edits_give_the_same_bytes():
    mine = edits({"op": "move", "path": "src/tiny", "to_new": "Misc"}, {"op": "hide", "part": "dir:src/j"})
    assert build_architecture(facts_with(BIG), mine).to_json() == build_architecture(facts_with(BIG), mine).to_json()


def test_bad_edits_are_refused():
    for bad in (
        {"op": "explode", "part": "x"},
        {"op": "rename", "part": "x"},
        {"op": "rename", "part": "x", "name": ""},
        {"op": "merge", "parts": ["only-one"], "into": "only-one"},
        {"op": "hide", "part": "x", "extra": 1},
    ):
        with pytest.raises(ValidationError):
            EditList.model_validate({"edits": [bad]})


def test_a_move_needs_exactly_one_target():
    out = build_architecture(facts_with(BIG), edits({"op": "move", "path": "src/a", "to": "dir:src/b", "to_new": "X"}))
    assert "exactly one" in out.edits_unmatched[0].reason


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("https://GitHub.com/Owner/Repo.git", "https://github.com/Owner/Repo"),
        ("https://github.com/Owner/Repo/", "https://github.com/Owner/Repo.git/"),
        ("git@GitHub.com:Owner/Repo.git", "git@github.com:Owner/Repo"),
    ],
)
def test_the_same_git_project_has_one_key(one, other):
    assert project_key(one) == project_key(other)


def test_different_projects_and_folders_have_different_keys(tmp_path):
    assert project_key("https://github.com/a/Repo") != project_key("https://github.com/a/repo")  # the path keeps its case
    (tmp_path / "x").mkdir()
    assert project_key(str(tmp_path / "x" / "..")) == project_key(str(tmp_path))
