"""Tasks of an entry point and the tour of one task. Nothing is run, no model is called."""

from pathlib import Path

import pytest

from pipelens.importer import tour as tour_module
from pipelens.importer.facts import FactGraph
from pipelens.importer.repo import ImportRecord, ImportRepo
from pipelens.importer.tasks import TaskFinder, TaskPlan
from pipelens.importer.tour import Tour, UnknownTask, build_tour, list_starts
from tests.importer.helpers import write_project
from tests.importer.test_tour import check_balanced, map_of

CLI = """
export function runCli(argv: string[]) {
  return main(argv);
}

function main(argv: string[]) {
  const parsed = parse(argv);
  openLog();
  switch (parsed.kind) {
    case "board-new":
      return boardNew();
    case "board-list": {
      openLog();
      return boardList();
    }
    case "post":
    case "say":
      return post(parsed);
    case "daemon":
      return daemon();
    case "help":
      return 0;
  }
  closeLog();
}

function parse(argv: string[]) {
  switch (argv[0]) {
    case "board":
      return parseBoard(argv);
    case "post":
      return parsePost(argv);
    case "daemon":
      return parseDaemon(argv);
  }
  usage();
}

function parseBoard(argv: string[]) {
  switch (argv[1]) {
    case "new": return readTitle(argv);
    case "list": return readFlags(argv);
    case "gone": return usage();
  }
}

function parsePost(argv: string[]) { readFlags(argv); }
function parseDaemon(argv: string[]) { readFlags(argv); }
function readTitle(argv: string[]) {}
function readFlags(argv: string[]) {}
function usage() {}
function openLog() {}
function closeLog() {}
function boardNew() { request("new"); }
function boardList() { request("list"); }
function post(p: any) { request("post"); }
function daemon() { parse([]); }
function request(kind: string) {}
"""
PACKAGE = '{"name": "demo", "bin": {"demo": "cli.ts"}}'
START = "fn:ts:cli.ts:runCli"


def fn(name: str) -> str:
    return f"fn:ts:cli.ts:{name}"


@pytest.fixture(scope="module")
def project(tmp_path_factory) -> Path:
    files = {"package.json": PACKAGE, "cli.ts": CLI + "\nrunCli(process.argv);\n"}
    return write_project(tmp_path_factory.mktemp("tasks") / "demo", files)


@pytest.fixture(scope="module")
def cli(project):
    return map_of(project)


def start_of(cli, function: str):
    return next(s for s in list_starts(*cli) if s.function == function)


def tour_of(cli, label: str, start: str = START) -> Tour:
    task = next(t for t in start_of(cli, start).tasks if t.label == label)
    tour = build_tour(*cli, start, task.id)
    check_balanced(tour)
    return tour


def entered(tour: Tour) -> list[str]:
    return [s.function.rsplit(":", 1)[1] for s in tour.stops if s.kind == "enter"]


# --------------------------------------------------------------------------- which tasks


def test_an_entry_point_gets_the_tasks_of_the_choice_below_it(cli):
    start = start_of(cli, START)
    assert start.reasons  # an entry point
    assert [t.label for t in start.tasks] == ["board-new", "board-list", "post, say", "daemon"]  # help calls nothing
    assert {t.function for t in start.tasks} == {fn("main")}
    assert start.tasks[1].calls == [fn("openLog"), fn("boardList")]
    assert len({t.id for t in start.tasks}) == 4


def test_every_other_function_gets_only_its_own_tasks(cli):
    assert [t.label for t in start_of(cli, fn("parse")).tasks] == ["board", "post", "daemon"]
    assert [t.label for t in start_of(cli, fn("parseBoard")).tasks] == ["new", "list", "gone"]
    assert start_of(cli, fn("daemon")).tasks == []  # it calls parse, but it is no entry point


def test_a_near_choice_beats_a_bigger_one_further_away(tmp_path):
    def choose(name: str, ways: int) -> str:
        arms = "".join(f'    if cmd == "{name}{i}":\n        leaf()\n' for i in range(ways))
        return f"def {name}(cmd):\n{arms}"

    source = (
        "def leaf():\n    pass\n\n\n" + choose("far", 6) + "\n\ndef hop(cmd):\n    far(cmd)\n\n\n"
        + choose("near", 5) + "\n\ndef main(cmd):\n    hop(cmd)\n    near(cmd)\n"
    )
    cli = map_of(write_project(tmp_path / "pkg", {"app.py": source}))
    assert {t.function for t in start_of(cli, "fn:app.main").tasks} == {"fn:app.near"}  # 5 / 2 against 6 / 3


def test_a_choice_five_calls_away_is_too_far(tmp_path):
    def chain(length: int) -> str:
        hops = "".join(f"def hop{i}(cmd):\n    hop{i + 1}(cmd)\n\n\n" for i in range(1, length))
        ways = "".join(f'    if cmd == "{n}":\n        leaf()\n' for n in "abc")
        return f"def leaf():\n    pass\n\n\ndef main(cmd):\n    hop1(cmd)\n\n\n{hops}def hop{length}(cmd):\n{ways}"

    for length, count in ((4, 3), (5, 0)):
        cli = map_of(write_project(tmp_path / f"p{length}", {"app.py": chain(length)}))
        assert len(start_of(cli, "fn:app.main").tasks) == count


def test_python_and_rust_have_tasks_too(tmp_path):
    source = (
        "def add():\n    pass\n\n\ndef main(cmd):\n    match cmd:\n"
        + "".join(f'        case "{n}":\n            add()\n' for n in "abc")
    )
    cli = map_of(write_project(tmp_path / "py", {"app.py": source}))
    assert [t.label for t in start_of(cli, "fn:app.main").tasks] == ["a", "b", "c"]
    arms = "".join(f"        Cmd::{n} => add(),\n" for n in ("Add", "List", "Quit"))
    files = {
        "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n',
        "src/main.rs": f"fn add() {{}}\nfn main() {{\n    match read() {{\n{arms}    }}\n}}\n",
    }
    cli = map_of(write_project(tmp_path / "rs", files))
    assert [t.label for t in start_of(cli, "fn:rs:src/main.rs:main").tasks] == ["Add", "List", "Quit"]


# --------------------------------------------------------------------------- the walk


def test_one_task_leaves_the_other_branches_out(cli):
    tour = tour_of(cli, "post, say")
    assert tour.task == "post, say"
    assert entered(tour) == [
        "runCli", "main", "parse", "parsePost", "readFlags", "usage", "openLog", "post", "request", "closeLog"
    ]  # fmt: skip
    assert "left out" not in "".join(s.text for s in tour.stops)


def test_the_label_is_looked_for_piece_by_piece(cli):
    """The branch "board" begins "board-new"; then "new" is looked for, also in the function that branch calls."""
    names = entered(tour_of(cli, "board-new"))
    assert names[2:5] == ["parse", "parseBoard", "readTitle"]
    assert "readFlags" not in names and "boardNew" in names and "boardList" not in names


def test_none_of_the_branches_fits(tmp_path):
    files = {"package.json": PACKAGE, "cli.ts": CLI.replace('case "post":\n      return parsePost', 'case "p":\n      return parsePost')
             + "\nrunCli(process.argv);\n"}
    cli = map_of(write_project(tmp_path / "demo", files))
    tour = tour_of(cli, "post, say")
    assert entered(tour)[2:5] == ["parse", "usage", "openLog"]
    stop = tour.stops[2]
    line = next(c.line for f in cli[0].functions if f.id == fn("parse") for c in f.choices)
    assert stop.text == (
        f"`main` calls `parse`. No branch on `argv[0]` (line {line}) is named after this task,"
        " so the calls in those branches are left out."
    )


def test_everything_is_walked_inside_the_chosen_branch(cli):
    """daemon calls parse again: walked in part before the choice, so now it is walked in full."""
    tour = tour_of(cli, "daemon")
    names = entered(tour)
    after = names[names.index("daemon") :]
    assert after[:3] == ["daemon", "parse", "parseBoard"]
    assert {"readTitle", "parsePost", "usage"} <= set(after)


def test_a_task_of_the_choosing_function_itself(cli):
    tour = tour_of(cli, "list", fn("parseBoard"))
    assert entered(tour) == ["parseBoard", "readFlags"]


def test_the_way_to_the_choice_is_followed_through_another_choice(tmp_path):
    """The call that leads on stands in a branch whose name has nothing to do with the task."""
    ways = "".join(f'    if cmd == "{n}":\n        {n}()\n' for n in ("add", "drop", "show"))
    source = (
        "".join(f"def {n}():\n    pass\n\n\n" for n in ("add", "drop", "show", "gui", "web"))
        + f"def run(cmd):\n{ways}\n\n"
        + "def main(mode, cmd):\n    if mode == 'gui':\n        gui()\n    elif mode == 'cli':\n        run(cmd)\n"
        + "    elif mode == 'web':\n        web()\n"
    )
    cli = map_of(write_project(tmp_path / "pkg", {"app.py": source}))
    start = start_of(cli, "fn:app.main")
    # main itself has three tasks at 0 calls away, so ask for run's by its own plan.
    assert {t.label for t in start.tasks} == {"gui", "cli", "web"}
    index = tour_module._Index(*cli)
    run = index.functions["fn:app.run"]
    branch = run.choices[0].branches[1]
    finder = TaskFinder(index.functions, index.calls_on_map, set())
    way = {**finder._way("fn:app.main", run.id), run.id: branch.line}
    task = finder.tasks(run.id)[1]
    plan = TaskPlan(task, run.choices[0], branch, way)
    main = index.functions["fn:app.main"]
    shown = [callee for line, callee in index.calls_on_map(main.id) if plan.step(main, line, plan.start).shown]
    assert shown == [run.id]


@pytest.mark.parametrize("limit", range(3, 24))
def test_a_cut_keeps_every_return(cli, monkeypatch, limit):
    monkeypatch.setattr(tour_module, "MAX_STOPS", limit)
    tour = tour_of(cli, "daemon")
    assert len(tour.stops) <= limit and tour.cut is not None


def test_without_a_task_nothing_changes(cli):
    tour = build_tour(*cli, START)
    assert tour.task is None
    assert {"boardNew", "boardList", "post", "daemon"} <= set(entered(tour))


def test_a_task_must_belong_to_the_start(cli):
    other = start_of(cli, fn("parseBoard")).tasks[0].id
    for task in ("nope", "", other):
        with pytest.raises(UnknownTask):
            build_tour(*cli, START, task)


# --------------------------------------------------------------------------- the routes


def test_api_gives_tasks_one_tour_and_422(client, project):
    import_id = client.post("/api/imports", json={"path": str(project)}).json()["import_id"]
    starts = client.get(f"/api/imports/{import_id}/tour/starts").json()
    start = next(s for s in starts if s["function"] == START)
    task = next(t for t in start["tasks"] if t["label"] == "post, say")
    url = f"/api/imports/{import_id}/tour"
    tour = client.get(url, params={"start": START, "task": task["id"]})
    assert tour.status_code == 200 and tour.json()["task"] == "post, say"
    assert client.get(url, params={"start": START}).json()["task"] is None
    for bad in ("nope", ""):
        refused = client.get(url, params={"start": START, "task": bad})
        assert refused.status_code == 422
    assert client.get(url, params={"start": "fn:nope", "task": task["id"]}).status_code == 422


def test_an_import_stored_before_choices_has_no_tasks(client, settings, cli, project):
    graph, flow = cli
    stored = graph.model_dump(mode="json")
    for function in stored["functions"]:
        del function["choices"]
    repo = ImportRepo(settings.db_path)
    repo.create(ImportRecord(id="imp_old", status="pending", source="old", project_root=str(project)))
    repo.finish("imp_old", flow, FactGraph.model_validate(stored), [])
    starts = client.get("/api/imports/imp_old/tour/starts")
    assert starts.status_code == 200 and all(s["tasks"] == [] for s in starts.json())
    tour = client.get("/api/imports/imp_old/tour", params={"start": START}).json()
    assert tour["stops"] == build_tour(graph, flow, START).model_dump(mode="json")["stops"]
