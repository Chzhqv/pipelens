"""Order, parallel branches, condition skip, fail-fast and cancel."""

from tests.conftest import load_sample
from tests.runner.stubs import chain, code, condition, flow, input_node, output
from tests.runs_util import WS_BASE, of_type, read_events, run_to_end, start_run


def types_and_nodes(events):
    return [(e["type"], e.get("node_id")) for e in events]


def test_nodes_run_in_dependency_order(client, stubs):
    # Listed backwards on purpose: order must come from the edges.
    nodes = [output("out", ["r"]), code("b"), code("a"), input_node()]
    events = run_to_end(client, flow(nodes, ["in.x>a.x", "a.x>b.x", "b.x>out.r"]), {"x": "hi"})

    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert types_and_nodes(events) == [
        ("run_started", None),
        ("node_started", "in"),
        ("node_finished", "in"),
        ("node_started", "a"),
        ("node_finished", "a"),
        ("node_started", "b"),
        ("node_finished", "b"),
        ("node_started", "out"),
        ("node_finished", "out"),
        ("run_finished", None),
    ]
    assert events[-1]["status"] == "succeeded"
    assert events[-1]["outputs"] == {"r": "hi"}


def two_branches(**settings):
    nodes = [input_node(), code("a", "sleep 0.2"), code("b", "sleep 0.2"), output("out", ["a", "b"])]
    return flow(nodes, ["in.x>a.x", "in.x>b.x", "a.x>out.a", "b.x>out.b"], **settings)


def test_branches_run_in_parallel(client, stubs):
    events = run_to_end(client, two_branches())
    assert events[-1]["status"] == "succeeded"
    assert stubs.max_running == 2


def test_max_parallel_limits_running_nodes(client, stubs):
    events = run_to_end(client, two_branches(max_parallel=1))
    assert events[-1]["status"] == "succeeded"
    assert stubs.max_running == 1


def branching_flow():
    """in -> if -> (true) a -> a2 / (false) b, all into one output node."""
    nodes = [input_node(), condition(), code("a"), code("a2"), code("b"), output("out", ["yes", "no"])]
    wires = ["in.x>if.value", "if.true>a.x", "a.x>a2.x", "if.false>b.x", "a2.x>out.yes", "b.x>out.no"]
    return flow(nodes, wires)


def test_condition_skips_the_branch_not_taken_downstream(client, stubs):
    events = run_to_end(client, branching_flow(), {"x": ""})  # "" is falsy -> false branch

    skipped = of_type(events, "node_skipped")
    assert set(skipped) == {"a", "a2"}
    assert {e["reason"] for e in skipped.values()} == {"branch_not_taken"}
    assert "b" in of_type(events, "node_finished")
    # the output node runs with what it has
    assert events[-1]["status"] == "succeeded"
    assert events[-1]["outputs"] == {"no": ""}


def test_output_node_is_skipped_when_nothing_reaches_it(client, stubs):
    nodes = [input_node(), code("a", "omit"), output("out", ["r"])]
    events = run_to_end(client, flow(nodes, ["in.x>a.x", "a.x>out.r"]))
    assert set(of_type(events, "node_skipped")) == {"out"}
    assert events[-1]["outputs"] == {}


def test_failure_stops_the_whole_run(client, stubs):
    nodes = [input_node(), code("bad", "fail"), code("slow", "sleep 30"), code("after"), output("out", ["a", "b"])]
    wires = ["in.x>bad.x", "in.x>slow.x", "bad.x>after.x", "after.x>out.a", "slow.x>out.b"]
    events = run_to_end(client, flow(nodes, wires))

    failed = of_type(events, "node_failed")["bad"]
    assert failed["error"] == {"kind": "code", "message": "boom", "detail": "stub traceback"}
    reasons = {node: e["reason"] for node, e in of_type(events, "node_skipped").items()}
    assert reasons == {"slow": "cancelled", "after": "upstream_failed", "out": "upstream_failed"}
    assert stubs.cancelled == ["slow"]
    assert events[-1]["status"] == "failed"
    assert events[-1]["error"]["message"] == "boom"
    assert client.get(f"/api/runs/{events[0]['run_id']}").json()["status"] == "failed"


def test_unexpected_exception_is_an_internal_error(client, stubs):
    events = run_to_end(client, chain("crash"))
    error = of_type(events, "node_failed")["a"]["error"]
    assert error["kind"] == "internal"
    assert "unexpected" in error["message"] and "Traceback" in error["detail"]


def test_cancel(client, stubs):
    run_id = start_run(client, chain("sleep 30"))
    with client.websocket_connect(f"{WS_BASE}/api/runs/{run_id}/events") as ws:
        while ws.receive_json()["type"] != "node_log":  # wait until node "a" is sleeping
            pass
        assert client.post(f"/api/runs/{run_id}/cancel").status_code == 202
    events = read_events(client, run_id)

    reasons = {node: e["reason"] for node, e in of_type(events, "node_skipped").items()}
    assert reasons == {"a": "cancelled", "out": "cancelled"}
    assert stubs.cancelled == ["a"]
    assert events[-1]["status"] == "cancelled"
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "cancelled" and run["finished_at"] is not None
    assert client.post(f"/api/runs/{run_id}/cancel").status_code == 202  # cancelling again is harmless


def test_map_flow_is_refused(client, stubs):
    response = client.post("/api/runs", json={"flow": load_sample("map_support_bot.json")})
    assert response.status_code == 422
    assert "map" in response.json()["errors"][0]["message"]


def test_invalid_flow_is_refused(client, stubs):
    broken = chain()
    broken["edges"].pop()  # output input no longer connected
    response = client.post("/api/runs", json={"flow": broken})
    assert response.status_code == 422
    assert response.json()["errors"][0]["code"] == "input_missing"


def test_missing_run_input_is_refused(client, stubs):
    no_default = flow([input_node(default=None), output("out", ["r"])], ["in.x>out.r"])
    response = client.post("/api/runs", json={"flow": no_default})
    assert response.status_code == 422
    assert response.json()["errors"][0]["port"] == "x"


def test_output_that_is_not_json_fails_the_node(client, stubs):
    async def bad_output(node, inputs, ctx):
        return {"x": object()}

    client.app.state.runs.executors["code"] = bad_output
    events = run_to_end(client, chain())
    assert of_type(events, "node_failed")["a"]["error"]["kind"] == "internal"
