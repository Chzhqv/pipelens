"""A hand-written recording becomes a RecordedTour and an Overlay. Nothing is run.

The tour is also kept as a snapshot (hand_written.tour.json), which the frontend may play in its tests.
If the rules change on purpose, rewrite it with:
    cd backend && ../.venv/bin/python -m tests.recording.test_to_tour
"""

import json
from pathlib import Path

import pytest

from pipelens.importer.tour import Tour, build_tour
from pipelens.recording.format import RecordedEvent, Recording, RecordedTour
from pipelens.recording.overlay import build_overlay
from pipelens.recording.to_tour import MAX_STOPS, build_recorded_tour, took
from tests.importer.helpers import SUPPORT_BOT
from tests.importer.test_tour import map_of

HERE = Path(__file__).parent
RECORDING = HERE / "hand_written.recording.json"
SNAPSHOT = HERE / "hand_written.tour.json"


@pytest.fixture(scope="module")
def support_bot():
    return map_of(SUPPORT_BOT)


def hand_written() -> Recording:
    return Recording.model_validate_json(RECORDING.read_text())


def tour_json(tour: RecordedTour) -> str:
    return tour.model_dump_json(indent=2) + "\n"


def box(flow, function_id):
    return next(n.id for n in flow.nodes if function_id in getattr(n.settings, "fact_ids", []))


def test_hand_written_recording_matches_snapshot(support_bot):
    graph, flow = support_bot
    assert tour_json(build_recorded_tour(hand_written(), graph, flow)) == SNAPSHOT.read_text()


def test_hand_written_recording_becomes_a_tour(support_bot):
    graph, flow = support_bot
    tour = build_recorded_tour(hand_written(), graph, flow)
    assert (tour.source, tour.start, tour.recording_id) == ("trace", "fn:support_bot.main.main", "rec_0123456789ab")
    assert tour.cut == "1 other thread is not shown."
    enters = [s.function.rsplit(".", 1)[1] for s in tour.stops if s.kind == "enter"]
    # _helper is not on the map: no stop, and find_order_id hangs under handle_shipping
    assert enters == ["main", "handle_ticket", "classify_ticket", "_normalise", "route", "handle_shipping",
                      "find_order_id", "fetch_order_status", "load_faq"]
    texts = [s.text for s in tour.stops]
    assert texts[0] == "Start: `main`. Took 1.2 s."
    assert "`handle_ticket` called `classify_ticket`. Took 3 ms." in texts
    assert "`fetch_order_status` raised `HTTPError`. Back in `handle_shipping`." in texts
    assert "`handle_shipping` called `load_faq` 12 times in a row. The first call took 120 µs." in texts
    find = next(s for s in tour.stops if s.kind == "enter" and s.function.endswith("find_order_id"))
    assert find.from_node_id == box(flow, "fn:support_bot.router.handle_shipping")
    assert find.line == 33 and find.file == "support_bot/router.py"  # the call line of the map's edge
    load = next(s for s in tour.stops if s.kind == "enter" and s.function.endswith("load_faq"))
    assert (load.repeats, load.duration_us, load.line, load.file) == (12, 120, 9, "support_bot/retrieve.py")
    assert all(s.confidence == "exact" and s.option is None and s.seen_at is None for s in tour.stops)
    assert [s.n for s in tour.stops] == list(range(1, len(tour.stops) + 1))
    # balanced like a stage 1 tour: every enter but the first has its return, depths step by one
    stack = [tour.stops[0].function]
    for stop in tour.stops[1:]:
        if stop.kind == "enter":
            stack.append(stop.function)
        else:
            stack.pop()
            assert stop.function == stack[-1] and stop.backwards == (stop.edge_id is not None)
        assert stop.depth == len(stack) - 1
    assert stack == [tour.start]


def test_recorded_stops_are_stage_1_stops_plus_three_fields(support_bot):
    graph, flow = support_bot
    static = build_tour(graph, flow, "fn:support_bot.main.main").stops[0]
    recorded = build_recorded_tour(hand_written(), graph, flow).stops[0]
    assert set(recorded.model_dump()) - set(static.model_dump()) == {"duration_us", "repeats", "preview"}
    assert set(RecordedTour.model_fields) - set(Tour.model_fields) == {"recording_id"}


def test_overlay_of_the_hand_written_recording(support_bot):
    graph, flow = support_bot
    overlay = build_overlay(hand_written(), graph, flow)
    edge = {(e.source, e.target): e.id for e in flow.edges if e.kind == "calls"}
    shipping = box(flow, "fn:support_bot.router.handle_shipping")
    route = box(flow, "fn:support_bot.router.route")
    assert overlay.used_edges[edge[(route, shipping)]] == 1
    assert edge[(route, box(flow, "fn:support_bot.router.handle_billing"))] in overlay.unused_edges
    # find_order_id was reached through _helper, which has no box: the player moves the dot over
    # handle_shipping -> find_order_id, so that arrow counts as used
    assert edge[(shipping, box(flow, "fn:support_bot.tools.find_order_id"))] in overlay.used_edges
    missed = {(m.caller_name, m.callee_name): m for m in overlay.missed}
    assert set(missed) == {("handle_shipping", "_helper"), ("_helper", "find_order_id"), ("handle_shipping", "load_faq")}
    helper = missed[("handle_shipping", "_helper")]
    assert (helper.reason, helper.callee, helper.from_node_id) == ("not_on_map", None, None)
    load = missed[("handle_shipping", "load_faq")]
    assert (load.reason, load.count, load.from_node_id) == ("no_arrow", 12, shipping)
    assert load.to_node_id == box(flow, "fn:support_bot.retrieve.load_faq")
    # the call of find_order_id on thread 1 has no recorded caller: it is no arrow at all
    assert missed[("_helper", "find_order_id")].count == 1


def test_tour_is_cut_at_400_stops(support_bot):
    graph, flow = support_bot
    events, n = [], 0

    def add(kind, name, file, line, depth, function):
        nonlocal n
        n += 1
        events.append(RecordedEvent(n=n, kind=kind, name=name, file=file, line=line, t_us=n, depth=depth,
                                    function=function))

    add("call", "main", "support_bot/main.py", 15, 0, "fn:support_bot.main.main")
    for _ in range(300):  # alternating, so nothing folds
        add("call", "handle_ticket", "support_bot/main.py", 9, 1, "fn:support_bot.main.handle_ticket")
        add("return", "handle_ticket", "support_bot/main.py", 12, 1, "fn:support_bot.main.handle_ticket")
    recording = hand_written().model_copy(update={"events": events})
    tour = build_recorded_tour(recording, graph, flow)
    assert len(tour.stops) <= MAX_STOPS
    assert tour.cut == f"The recorded tour stops after {MAX_STOPS} stops, so it does not show every call."
    assert tour.stops[-1].kind == "return"


def test_empty_recording_gives_an_empty_tour(support_bot):
    graph, flow = support_bot
    tour = build_recorded_tour(hand_written().model_copy(update={"events": []}), graph, flow)
    assert (tour.start, tour.stops, tour.cut) == ("", [], "Nothing on the map was called on the main thread.")


@pytest.mark.parametrize(("us", "text"), [(250, "250 µs"), (3000, "3 ms"), (3200, "3.2 ms"), (45_600, "45 ms"),
                                          (1_250_000, "1.2 s")])
def test_durations_read_plainly(us, text):
    assert took(us) == text


if __name__ == "__main__":
    graph, flow = map_of(SUPPORT_BOT)
    SNAPSHOT.write_text(tour_json(build_recorded_tour(hand_written(), graph, flow)))
    print(f"wrote {SNAPSHOT}")
    print(json.dumps(json.loads(SNAPSHOT.read_text())["stops"][1], indent=2))
