"""Run a single node through the real engine: input -> node -> output."""

from tests.runs_util import of_type, run_to_end


def node(node_type: str, settings: dict, inputs: list = (), outputs: list = ()) -> dict:
    """`inputs` and `outputs` are port names, or (name, type) pairs."""

    def port(spec):
        name, port_type = spec if isinstance(spec, tuple) else (spec, "any")
        return {"name": name, "type": port_type}

    return {
        "id": "n",
        "type": node_type,
        "label": "n",
        "position": {"x": 0, "y": 0},
        "inputs": [port(p) for p in inputs],
        "outputs": [port(p) for p in outputs],
        "settings": settings,
    }


def wrap(tested: dict, **flow_settings) -> dict:
    """Put an input node before and an output node after the tested node."""
    sources = tested["inputs"] or [{"name": "unused", "type": "text"}]
    source = {
        "id": "in",
        "type": "input",
        "label": "in",
        "position": {"x": 0, "y": 0},
        "outputs": [{"name": p["name"], "type": p["type"]} for p in sources],
        "settings": {"fields": [{"name": p["name"], "type": p["type"], "default": ""} for p in sources]},
    }
    names = [p["name"] for p in tested["outputs"]]
    sink = {
        "id": "out",
        "type": "output",
        "label": "out",
        "position": {"x": 0, "y": 0},
        "inputs": [{"name": n, "type": "any"} for n in names],
        "settings": {"fields": names},
    }
    wires = [("in", p["name"], "n", p["name"]) for p in tested["inputs"]]
    wires += [("n", n, "out", n) for n in names]
    edges = [
        {"id": f"e{i}", "source": a, "sourceHandle": b, "target": c, "targetHandle": d}
        for i, (a, b, c, d) in enumerate(wires)
    ]
    return {
        "schema_version": 1,
        "id": "flow_one_node",
        "name": "One node",
        "nodes": [source, tested, sink],
        "edges": edges,
        "settings": flow_settings,
    }


class Result:
    def __init__(self, events: list[dict]) -> None:
        self.events = events
        self.finished = of_type(events, "node_finished").get("n")
        failed = of_type(events, "node_failed").get("n")
        self.error = failed["error"] if failed else None
        self.status = events[-1]["status"]
        self.outputs = events[-1]["outputs"]
        self.logs = [e["message"] for e in events if e["type"] == "node_log"]
        self.tokens = [e["text"] for e in events if e["type"] == "node_token"]


def run_node(client, tested: dict, inputs: dict | None = None, **flow_settings) -> Result:
    return Result(run_to_end(client, wrap(tested, **flow_settings), inputs))
