"""Stub executors and tiny flow builders for engine tests.

A stub "code" node does what its `settings.code` says:
    echo            pass the first input on to every output port
    sleep <seconds> wait, then echo
    fail            raise a NodeError
    crash           raise an ordinary exception
    omit            return no outputs at all
"""

import asyncio

from pipelens.runner.errors import NodeError


class Stubs:
    def __init__(self) -> None:
        self.now_running = 0
        self.max_running = 0
        self.cancelled: list[str] = []

    @property
    def executors(self) -> dict:
        return {"input": self.input, "output": self.output, "code": self.code, "condition": self.condition}

    async def input(self, node, inputs, ctx):
        return {f.name: ctx.run_inputs.get(f.name, f.default) for f in node.settings.fields}

    async def output(self, node, inputs, ctx):
        return inputs

    async def condition(self, node, inputs, ctx):
        value = inputs["value"]
        return {"true": value} if value else {"false": value}

    async def code(self, node, inputs, ctx):
        command, _, argument = node.settings.code.partition(" ")
        if command == "fail":
            raise NodeError("code", "boom", "stub traceback")
        if command == "crash":
            raise RuntimeError("unexpected")
        if command == "omit":
            return {}
        self.now_running += 1
        self.max_running = max(self.max_running, self.now_running)
        try:
            if command == "sleep":
                ctx.log(f"sleeping {argument}")
                await asyncio.sleep(float(argument))
        except asyncio.CancelledError:
            self.cancelled.append(node.id)
            raise
        finally:
            self.now_running -= 1
        value = next(iter(inputs.values()), None)
        return {port.name: value for port in node.outputs}


def _node(node_id: str, node_type: str, settings: dict, inputs=(), outputs=()) -> dict:
    return {
        "id": node_id,
        "type": node_type,
        "label": node_id,
        "position": {"x": 0, "y": 0},
        "inputs": [{"name": n, "type": "any"} for n in inputs],
        "outputs": [{"name": n, "type": "any"} for n in outputs],
        "settings": settings,
    }


def input_node(default="hello") -> dict:
    node = _node("in", "input", {"fields": [{"name": "x", "type": "any", "default": default}]}, outputs=["x"])
    return node


def code(node_id: str, command: str = "echo") -> dict:
    return _node(node_id, "code", {"mode": "inline", "code": command}, inputs=["x"], outputs=["x"])


def condition(node_id: str = "if") -> dict:
    settings = {"rules": [{"path": "", "op": "exists"}]}
    return _node(node_id, "condition", settings, inputs=["value"], outputs=["true", "false"])


def output(node_id: str, fields: list[str]) -> dict:
    return _node(node_id, "output", {"fields": fields}, inputs=fields)


def flow(nodes: list[dict], wires: list[str], **settings) -> dict:
    """`wires` look like "in.x>a.x"."""
    edges = []
    for index, wire in enumerate(wires):
        (source, source_port), (target, target_port) = (end.split(".") for end in wire.split(">"))
        edges.append(
            {
                "id": f"e{index}",
                "source": source,
                "sourceHandle": source_port,
                "target": target,
                "targetHandle": target_port,
            }
        )
    return {
        "schema_version": 1,
        "id": "flow_test",
        "name": "Test",
        "nodes": nodes,
        "edges": edges,
        "settings": settings,
    }


def chain(command: str = "echo") -> dict:
    """in -> a -> out"""
    return flow([input_node(), code("a", command), output("out", ["r"])], ["in.x>a.x", "a.x>out.r"])
