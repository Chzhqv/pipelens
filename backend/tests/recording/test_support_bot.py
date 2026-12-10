"""Recording support_bot through the offline launcher: the real order of its functions, and the overlay."""

import pytest

from tests.recording.helpers import SUPPORT_BOT, SUPPORT_BOT_COMMAND, calls, import_folder, record

ORDER = [
    "main",
    "handle_ticket",
    "classify_ticket",
    "_normalise",
    "route",
    "handle_shipping",
    "find_order_id",
    "fetch_order_status",
    "build_reply",
    "search",
    "load_faq",
]
MODULES = {
    "main": "main",
    "handle_ticket": "main",
    "classify_ticket": "classify",
    "_normalise": "classify",
    "route": "router",
    "handle_shipping": "router",
    "find_order_id": "tools",
    "fetch_order_status": "tools",
    "build_reply": "answer",
    "search": "retrieve",
    "load_faq": "retrieve",
}


@pytest.fixture
def recorded(client):
    import_id = import_folder(client, SUPPORT_BOT)
    return client, import_id, record(client, import_id, SUPPORT_BOT_COMMAND)


def box_of(flow: dict, function_id: str) -> str:
    return next(n["id"] for n in flow["nodes"] if function_id in n.get("settings", {}).get("fact_ids", []))


def test_support_bot_gives_the_real_order_with_fact_ids(recorded):
    client, import_id, recording = recorded
    assert recording["status"] == "finished", recording
    assert recording["exit_code"] == 0
    assert calls(recording) == ORDER
    assert calls(recording, thread=None) == ORDER  # one process, one thread
    call_events = [e for e in recording["events"] if e["kind"] == "call"]
    assert [e["function"] for e in call_events] == [f"fn:support_bot.{MODULES[n]}.{n}" for n in ORDER]
    assert [e["depth"] for e in call_events] == [0, 1, 2, 3, 2, 3, 4, 4, 4, 5, 6]
    assert recording["event_count"] == len(recording["events"]) == 22
    assert recording["events"][-1]["kind"] == "return" and recording["events"][-1]["name"] == "main"
    assert recording["dropped"] == 0 and recording["note"].startswith("Finished in ")
    assert all(e["preview"] is None for e in recording["events"])


def test_recorded_tour_plays_the_run(recorded):
    client, import_id, recording = recorded
    tour = client.get(f"/api/imports/{import_id}/recordings/{recording['id']}/tour").json()
    assert (tour["source"], tour["start"], tour["cut"]) == ("trace", "fn:support_bot.main.main", None)
    assert tour["recording_id"] == recording["id"] and tour["import_id"] == import_id
    enters = [s["function"].rsplit(".", 1)[1] for s in tour["stops"] if s["kind"] == "enter"]
    assert enters == ORDER
    assert len(tour["stops"]) == 2 * len(ORDER) - 1  # main has no return stop
    assert tour["stops"][0]["text"].startswith("Start: `main`. Took ")
    assert all(s["confidence"] == "exact" and s["duration_us"] is not None for s in tour["stops"])
    route = next(s for s in tour["stops"] if s["function"].endswith(".handle_shipping"))
    assert route["text"].startswith("`route` called `handle_shipping`. Took ")
    assert route["file"] == "support_bot/router.py" and route["line"] == 22  # the line of the map's call edge (the getattr)
    assert route["edge_id"] is not None and route["from_node_id"] != route["node_id"]
    assert tour["stops"][-1]["text"] == "Back in `main`."


def test_overlay_marks_only_the_handler_that_ran(recorded):
    client, import_id, recording = recorded
    flow = client.get(f"/api/imports/{import_id}").json()["flow"]
    overlay = client.get(f"/api/imports/{import_id}/recordings/{recording['id']}/overlay").json()
    route = box_of(flow, "fn:support_bot.router.route")

    def edge(target: str) -> str:
        box = box_of(flow, f"fn:support_bot.router.{target}")
        return next(e["id"] for e in flow["edges"] if (e["source"], e["target"], e["kind"]) == (route, box, "calls"))

    assert overlay["used_edges"][edge("handle_shipping")] == 1
    assert edge("handle_billing") in overlay["unused_edges"]
    assert edge("handle_other") in overlay["unused_edges"]
    assert edge("handle_billing") not in overlay["used_edges"]
    assert box_of(flow, "fn:support_bot.router.handle_billing") not in overlay["used_nodes"]
    assert box_of(flow, "fn:support_bot.retrieve.load_faq") in overlay["used_nodes"]
    calls_edges = [e["id"] for e in flow["edges"] if e["kind"] == "calls"]
    assert sorted(overlay["used_edges"]) + overlay["unused_edges"] == sorted(overlay["used_edges"]) + [
        e for e in calls_edges if e not in overlay["used_edges"]
    ]
    assert overlay["missed"] == []
