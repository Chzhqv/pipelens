"""Walkthrough stage 1, T1: the tour builder and its routes. Nothing is run, no model is called.

If the sample or the walk rules change on purpose, rewrite the snapshot with:
    cd backend && ../.venv/bin/python -m tests.importer.test_tour
"""

import ast
import asyncio
from pathlib import Path

import pytest

from pipelens.importer import tour as tour_module
from pipelens.importer.facts import FactGraph
from pipelens.importer.name import name_steps
from pipelens.importer.repo import ImportRecord, ImportRepo
from pipelens.importer.to_flow import to_flow
from pipelens.importer.tour import Tour, UnknownStart, build_tour, list_starts
from tests.importer.helpers import NO_ENTRY_LIB, SUPPORT_BOT, facts_of, write_project

SNAPSHOT = Path(__file__).with_name("support_bot.tour.json")
MAIN = "fn:support_bot.main.main"


async def _no_model(messages, model):
    raise RuntimeError("no model in tests")


def map_of(folder: Path):
    """The FactGraph and the map with plain names (one box per function), as an import without a key makes."""
    graph = facts_of(folder)
    steps = asyncio.run(name_steps(graph, llm=_no_model)).steps
    return graph, to_flow(graph, steps, "imp_test")


def tour_json(tour: Tour) -> str:
    return tour.model_dump_json(indent=2) + "\n"


def short(function_id: str) -> str:
    return function_id.rsplit(".", 1)[1]


def check_balanced(tour: Tour) -> None:
    """Every enter but the first has its return, depths go up and down by one, the walk ends at the start."""
    stack = [tour.stops[0].function]
    assert tour.stops[0].kind == "enter" and tour.stops[0].depth == 0
    for stop in tour.stops[1:]:
        if stop.kind == "enter":
            stack.append(stop.function)
        elif stop.kind == "return":
            stack.pop()
            assert stop.function == stack[-1]
        assert stop.depth == len(stack) - 1
    assert stack == [tour.start]
    assert [s.n for s in tour.stops] == list(range(1, len(tour.stops) + 1))


# --------------------------------------------------------------------------- support_bot


@pytest.fixture(scope="module")
def support_bot():
    return map_of(SUPPORT_BOT)


def test_support_bot_tour_matches_snapshot(support_bot):
    graph, flow = support_bot
    assert tour_json(build_tour(graph, flow, MAIN)) == SNAPSHOT.read_text()


def test_same_bytes_when_built_twice(support_bot):
    for folder in (SUPPORT_BOT, NO_ENTRY_LIB):
        graph, flow = map_of(folder)
        again_graph, again_flow = map_of(folder)
        for start in list_starts(graph, flow):
            first = tour_json(build_tour(graph, flow, start.function))
            assert first == tour_json(build_tour(again_graph, again_flow, start.function))
        assert [s.model_dump_json() for s in list_starts(graph, flow)] == [
            s.model_dump_json() for s in list_starts(again_graph, again_flow)
        ]


def test_tour_is_balanced_and_never_cut(support_bot):
    tour = build_tour(*support_bot, MAIN)
    check_balanced(tour)
    assert tour.cut is None
    assert (tour.source, tour.import_id, tour.start) == ("static", "imp_test", MAIN)


def test_first_stop_is_the_start_with_its_docstring(support_bot):
    first = build_tour(*support_bot, MAIN).stops[0]
    assert (first.kind, first.function, first.file, first.line) == ("enter", MAIN, "support_bot/main.py", 15)
    assert (first.from_node_id, first.edge_id, first.option, first.seen_at) == (None, None, None, None)
    assert first.text == "Start: `main`. Read a ticket from the command line and print the reply."


def test_calls_in_line_order_with_llm_and_http_between_them(support_bot):
    stops = build_tour(*support_bot, MAIN).stops
    # The calls made directly by a function, as (kind, line), in tour order.
    made_by: dict[str, list[tuple[str, int]]] = {}
    stack: list[str] = []
    for stop in stops:
        if stop.kind == "enter":
            if stack:
                made_by.setdefault(stack[-1], []).append(("enter", stop.line))
            stack.append(stop.function)
        elif stop.kind == "external":
            made_by.setdefault(stack[-1], []).append(("external", stop.line))
        else:
            stack.pop()
    for calls in made_by.values():
        lines = [line for _, line in calls]
        assert lines == sorted(lines)
    # build_reply: retrieve.search (line 10), then the Anthropic call (line 13).
    assert made_by["fn:support_bot.answer.build_reply"] == [("enter", 10), ("external", 13)]
    # classify_ticket: the OpenAI call (12), then _normalise (20).
    assert made_by["fn:support_bot.classify.classify_ticket"] == [("external", 12), ("enter", 20)]
    # handle_shipping: two calls, the HTTP call inside the second, then build_reply.
    assert made_by["fn:support_bot.router.handle_shipping"] == [("enter", 33), ("enter", 34), ("enter", 35)]
    llm = next(s for s in stops if s.kind == "external" and s.line == 12)
    assert llm.text == "`classify_ticket` calls an LLM (openai, chat.completions.create, model gpt-4o-mini)."
    assert (llm.node_id, llm.from_node_id, llm.edge_id, llm.backwards) == (llm.from_node_id, llm.node_id, None, False)
    http = next(s for s in stops if s.kind == "external" and s.file == "support_bot/tools.py")
    assert http.text == "`fetch_order_status` calls an HTTP service (requests, get)."


def test_text_of_a_project_call_and_its_return(support_bot):
    stops = build_tour(*support_bot, MAIN).stops
    enter = next(s for s in stops if s.kind == "enter" and short(s.function) == "classify_ticket")
    assert enter.text == "`handle_ticket` calls `classify_ticket`. Ask a model which category a ticket belongs to."
    back = stops[stops.index(enter) + 4]  # external, _normalise, its return, then back in handle_ticket
    assert back.kind == "return" and back.text == "Back in `handle_ticket`."


def test_route_targets_are_options_one_to_three(support_bot):
    stops = build_tour(*support_bot, MAIN).stops
    options = [(short(s.function), s.option, s.confidence) for s in stops if s.option]
    assert options == [
        ("handle_billing", (1, 3), "unknown"),
        ("handle_other", (2, 3), "unknown"),
        ("handle_shipping", (3, 3), "unknown"),
    ]
    for stop in stops:
        if stop.option:
            assert (stop.file, stop.line) == ("support_bot/router.py", 22)
            assert stop.text.endswith("One of 3 possible targets.")


def test_build_reply_is_walked_once_then_seen(support_bot):
    stops = build_tour(*support_bot, MAIN).stops
    visits = [s for s in stops if s.kind == "enter" and short(s.function) == "build_reply"]
    assert len(visits) == 3
    assert visits[0].seen_at is None
    assert [v.seen_at for v in visits[1:]] == [visits[0].n, visits[0].n]
    assert all(v.text.endswith(f"Shown before at stop {visits[0].n}.") for v in visits[1:])
    # Walked once: search is entered only after the first visit.
    assert [short(s.function) for s in stops if s.kind == "enter"].count("search") == 1
    # A visit that is not walked returns at once.
    for visit in visits[1:]:
        assert stops[visit.n].kind == "return"  # stops[n] is stop n + 1


def test_edges_and_boxes_come_from_the_map(support_bot):
    graph, flow = support_bot
    edges = {e.id: (e.source, e.target) for e in flow.edges}
    box = {i: n.id for n in flow.nodes for i in n.settings.fact_ids}
    stops = build_tour(graph, flow, MAIN).stops
    for previous, stop in zip(stops, stops[1:]):
        assert stop.node_id == box[stop.function]
        assert stop.from_node_id == previous.node_id
        if stop.kind == "enter":
            assert edges[stop.edge_id] == (stop.from_node_id, stop.node_id)
        elif stop.kind == "return":
            assert stop.backwards and edges[stop.edge_id] == (stop.node_id, stop.from_node_id)


def test_shared_box_has_no_edge():
    graph = facts_of(SUPPORT_BOT)

    async def one_box(messages, model):
        ids = ["fn:support_bot.classify.classify_ticket", "fn:support_bot.classify._normalise"]
        return '{"steps": [{"title": "Classify", "fact_ids": %s}]}' % str(ids).replace("'", '"')

    flow = to_flow(graph, asyncio.run(name_steps(graph, llm=one_box)).steps, "imp_test")
    stops = build_tour(graph, flow, "fn:support_bot.classify.classify_ticket").stops
    inner = [s for s in stops if short(s.function) == "_normalise"]
    assert inner and all(s.edge_id is None and not s.backwards for s in stops[1:])
    assert all(s.node_id == s.from_node_id for s in stops[1:])


def test_unknown_start_is_refused(support_bot):
    with pytest.raises(UnknownStart):
        build_tour(*support_bot, "fn:support_bot.nope")


# --------------------------------------------------------------------------- small fixtures


def test_recursive_function_is_entered_once_more_and_not_walked(tmp_path):
    project = write_project(
        tmp_path / "rec",
        {
            "rec/__init__.py": "",
            "rec/main.py": (
                "def countdown(n):\n"
                '    """Count down to zero."""\n'
                "    if n:\n"
                "        countdown(n - 1)\n"
                "\n\n"
                "def main():\n"
                "    countdown(3)\n"
            ),
        },
    )
    graph, flow = map_of(project)
    tour = build_tour(graph, flow, "fn:rec.main.main")
    check_balanced(tour)
    assert [(s.kind, short(s.function), s.seen_at) for s in tour.stops] == [
        ("enter", "main", None),
        ("enter", "countdown", None),
        ("enter", "countdown", 2),
        ("return", "countdown", None),
        ("return", "main", None),
    ]
    again = tour.stops[2]
    assert again.text == "`countdown` calls itself again, so it is not walked again."
    assert (again.line, again.edge_id) == (4, None)  # same box


def test_two_functions_that_call_each_other(tmp_path):
    project = write_project(
        tmp_path / "mut",
        {
            "mut/__init__.py": "",
            "mut/main.py": (
                "def is_even(n):\n"
                "    return True if n == 0 else is_odd(n - 1)\n"
                "\n\n"
                "def is_odd(n):\n"
                "    return False if n == 0 else is_even(n - 1)\n"
                "\n\n"
                "def main():\n"
                "    print(is_even(4))\n"
            ),
        },
    )
    graph, flow = map_of(project)
    tour = build_tour(graph, flow, "fn:mut.main.main")
    check_balanced(tour)
    assert [(s.kind, short(s.function), s.seen_at) for s in tour.stops] == [
        ("enter", "main", None),
        ("enter", "is_even", None),
        ("enter", "is_odd", None),
        ("enter", "is_even", 2),
        ("return", "is_odd", None),
        ("return", "is_even", None),
        ("return", "main", None),
    ]
    assert tour.stops[3].text == "`is_odd` calls `is_even`. It is still running from stop 2, so it is not walked again."
    # The return travels back along the same edge, backwards.
    assert tour.stops[4].edge_id == tour.stops[3].edge_id and tour.stops[4].backwards


def _fan_out(tmp_path: Path, count: int) -> Path:
    """main calls helper_1 ... helper_<count>, each calling one leaf of its own."""
    lines = []
    for i in range(1, count + 1):
        lines += [f"def leaf_{i}():\n    return {i}\n\n", f"def helper_{i}():\n    return leaf_{i}()\n\n"]
    lines.append("def main():\n" + "".join(f"    helper_{i}()\n" for i in range(1, count + 1)))
    return write_project(tmp_path / "fan", {"fan/__init__.py": "", "fan/main.py": "".join(lines)})


def test_stop_limit_ends_cleanly(tmp_path):
    graph, flow = map_of(_fan_out(tmp_path, 150))  # 1 + 150 * 4 = 601 stops without a limit
    tour = build_tour(graph, flow, "fn:fan.main.main")
    assert len(tour.stops) <= tour_module.MAX_STOPS == 400
    assert len(tour.stops) >= tour_module.MAX_STOPS - 3
    assert tour.cut == "The walkthrough stops after 400 stops, so it does not show every call."
    check_balanced(tour)
    enters = sum(s.kind == "enter" for s in tour.stops)
    returns = sum(s.kind == "return" for s in tour.stops)
    assert enters == returns + 1  # the start has no return


@pytest.mark.parametrize("limit", range(3, 30))
def test_stop_limit_at_every_point_of_support_bot(support_bot, monkeypatch, limit):
    monkeypatch.setattr(tour_module, "MAX_STOPS", limit)
    tour = build_tour(*support_bot, MAIN)
    assert len(tour.stops) <= limit
    assert tour.cut is not None
    check_balanced(tour)


def test_depth_limit_ends_cleanly(tmp_path):
    chain = "".join(f"def step_{i}():\n    step_{i + 1}()\n\n" for i in range(50)) + "def step_50():\n    pass\n"
    project = write_project(tmp_path / "deep", {"deep/__init__.py": "", "deep/main.py": chain})
    graph, flow = map_of(project)
    tour = build_tour(graph, flow, "fn:deep.main.step_0")
    assert tour.cut == "The walkthrough stops at call depth 40, so it does not show every call."
    assert max(s.depth for s in tour.stops) == tour_module.MAX_DEPTH
    check_balanced(tour)


# --------------------------------------------------------------------------- starts


def test_starts_put_entry_points_first(support_bot):
    starts = list_starts(*support_bot)
    first = starts[0]
    assert (first.function, first.label) == (MAIN, "main (support_bot/main.py)")
    assert "main() function" in first.reasons
    assert len(starts) == len(support_bot[0].functions)
    others = starts[1:]
    assert all(s.reasons == [] for s in others)
    graph = support_bot[0]
    where = {f.id: (f.file, f.line) for f in graph.functions}
    assert [where[s.function] for s in others] == sorted(where[s.function] for s in others)


def test_no_entry_lib_starts_list_all_public_functions():
    graph, flow = map_of(NO_ENTRY_LIB)
    starts = list_starts(graph, flow)
    public = [short(s.function) for s in starts if s.reasons == ["public function"]]
    assert sorted(public) == ["normalise", "slugify", "top_words", "word_count"]
    assert [short(s.function) for s in starts[:4]] == public  # roots first
    assert sorted(short(s.function) for s in starts[4:]) == ["_strip_tags", "_tokenise"]
    for start in starts:  # any function may start a tour
        check_balanced(build_tour(graph, flow, start.function))


# --------------------------------------------------------------------------- never runs code


FORBIDDEN_MODULES = ("subprocess", "os", "importlib", "runpy", "sys", "shutil", "multiprocessing", "ctypes")
FORBIDDEN_CALLS = ("exec", "eval", "compile", "__import__", "open")


def test_tour_module_cannot_start_processes_or_load_code():
    tree = ast.parse(Path(tour_module.__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            names = []
        for name in names:
            assert name.split(".")[0] not in FORBIDDEN_MODULES, name
        if isinstance(node, ast.Call):
            func = node.func
            called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            assert called not in FORBIDDEN_CALLS, called


# --------------------------------------------------------------------------- routes


def _finished_import(client, folder: Path = SUPPORT_BOT) -> str:
    response = client.post("/api/imports", json={"path": str(folder)})
    assert response.status_code == 202
    import_id = response.json()["import_id"]
    assert client.get(f"/api/imports/{import_id}").json()["status"] == "done"
    return import_id


def test_routes_give_starts_and_tour(client):
    import_id = _finished_import(client)
    starts = client.get(f"/api/imports/{import_id}/tour/starts")
    assert starts.status_code == 200, starts.text
    assert starts.json()[0]["function"] == MAIN
    response = client.get(f"/api/imports/{import_id}/tour", params={"start": MAIN})
    assert response.status_code == 200, response.text
    tour = response.json()
    assert (tour["import_id"], tour["start"], tour["source"], tour["cut"]) == (import_id, MAIN, "static", None)
    assert len(tour["stops"]) == 32
    assert [s["option"] for s in tour["stops"] if s["option"]] == [[1, 3], [2, 3], [3, 3]]
    # Same bytes as the snapshot, apart from the import id.
    expected = Tour.model_validate_json(SNAPSHOT.read_text()).model_copy(update={"import_id": import_id})
    assert Tour.model_validate(tour) == expected


def test_routes_work_for_a_graph_stored_before_the_walkthrough(client, settings):
    """An old import is just a stored flow plus FactGraph; nothing about tours is saved."""
    graph, flow = map_of(SUPPORT_BOT)
    repo = ImportRepo(settings.db_path)
    repo.create(ImportRecord(id="imp_old", status="pending", source="old", project_root=str(SUPPORT_BOT)))
    repo.finish("imp_old", flow, FactGraph.model_validate_json(graph.model_dump_json()), [])
    assert client.get("/api/imports/imp_old/tour/starts").status_code == 200
    response = client.get("/api/imports/imp_old/tour", params={"start": MAIN})
    assert response.status_code == 200
    assert response.json()["import_id"] == "imp_test"  # the id the stored map was made with
    assert tour_json(Tour.model_validate(response.json())) == SNAPSHOT.read_text()


def test_route_errors(client, settings):
    assert client.get("/api/imports/imp_nope/tour/starts").status_code == 404
    assert client.get("/api/imports/imp_nope/tour", params={"start": MAIN}).status_code == 404
    ImportRepo(settings.db_path).create(
        ImportRecord(id="imp_busy", status="parsing", source="x", project_root=str(SUPPORT_BOT))
    )
    assert client.get("/api/imports/imp_busy/tour/starts").status_code == 409
    assert client.get("/api/imports/imp_busy/tour", params={"start": MAIN}).status_code == 409
    import_id = _finished_import(client)
    bad = client.get(f"/api/imports/{import_id}/tour", params={"start": "fn:support_bot.nope"})
    assert bad.status_code == 422 and "not a function" in bad.json()["detail"]
    assert client.get(f"/api/imports/{import_id}/tour").status_code == 422  # no start at all


if __name__ == "__main__":
    SNAPSHOT.write_text(tour_json(build_tour(*map_of(SUPPORT_BOT), MAIN)))
    print(f"wrote {SNAPSHOT}")
