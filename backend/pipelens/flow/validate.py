"""Graph rules for flows (PLAN.md section 2.5).

`validate_flow(flow)` returns a list of problems. An empty list means the flow
is fine. It never raises for a bad flow: the canvas needs every problem at once
so it can paint the bad nodes red.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Literal

from jinja2 import meta
from jinja2.exceptions import TemplateSyntaxError
from jinja2.sandbox import SandboxedEnvironment
from pydantic import BaseModel

from pipelens.flow.schema import (
    PIPELINE_NODE_TYPES,
    CodeNode,
    ConditionNode,
    Flow,
    HttpNode,
    InputNode,
    LlmNode,
    Node,
    OutputNode,
    Port,
    PortType,
    PromptNode,
    RetrieverNode,
)

# source type -> target types it may connect to (table 2.2 in PLAN.md)
PORT_COMPAT: dict[str, frozenset[str]] = {
    "text": frozenset({"text", "any"}),
    "json": frozenset({"json", "any"}),
    "messages": frozenset({"messages", "any"}),
    "documents": frozenset({"documents", "json", "any"}),
    "bool": frozenset({"bool", "any"}),
    "any": frozenset({"text", "json", "messages", "documents", "bool", "any"}),
}

ErrorCode = Literal[
    "duplicate_id",
    "unknown_node",
    "unknown_port",
    "bad_edge_kind",
    "bad_node_type",
    "port_type",
    "input_taken",
    "input_missing",
    "cycle",
    "missing_input_node",
    "missing_output_node",
    "ports_mismatch",
    "bad_template",
    "bad_settings",
]


class FlowError(BaseModel):
    code: ErrorCode
    message: str
    node_id: str | None = None
    edge_id: str | None = None
    port: str | None = None


_jinja = SandboxedEnvironment()


def template_variables(*templates: str) -> set[str]:
    """Names used as {{ variable }} in Jinja2 templates. Raises TemplateSyntaxError."""
    names: set[str] = set()
    for t in templates:
        if t:
            names |= meta.find_undeclared_variables(_jinja.parse(t))
    return names


def port_compatible(source: PortType, target: PortType) -> bool:
    return target in PORT_COMPAT[source]


def validate_flow(flow: Flow) -> list[FlowError]:
    errors: list[FlowError] = []
    nodes: dict[str, Node] = {}

    # 1. unique ids
    for n in flow.nodes:
        if n.id in nodes:
            errors.append(FlowError(code="duplicate_id", message=f"Two nodes have id '{n.id}'.", node_id=n.id))
        nodes[n.id] = n
    seen_edges: set[str] = set()
    for e in flow.edges:
        if e.id in seen_edges:
            errors.append(FlowError(code="duplicate_id", message=f"Two edges have id '{e.id}'.", edge_id=e.id))
        seen_edges.add(e.id)
        # 2. edges point to existing nodes
        for end in (e.source, e.target):
            if end not in nodes:
                errors.append(
                    FlowError(code="unknown_node", message=f"Edge '{e.id}' points to missing node '{end}'.", edge_id=e.id)
                )

    for n in flow.nodes:
        errors += _check_unique_ports(n)

    if flow.meta.mode == "map":
        errors += _validate_map(flow, nodes)
    else:
        errors += _validate_pipeline(flow, nodes)
    return errors


def _check_unique_ports(n: Node) -> list[FlowError]:
    errors = []
    for side, ports in (("input", n.inputs), ("output", n.outputs)):
        names = [p.name for p in ports]
        for name in {x for x in names if names.count(x) > 1}:
            errors.append(
                FlowError(code="duplicate_id", message=f"Two {side} ports named '{name}'.", node_id=n.id, port=name)
            )
    return errors


# --------------------------------------------------------------------------- map


def _validate_map(flow: Flow, nodes: dict[str, Node]) -> list[FlowError]:
    errors = []
    for n in flow.nodes:
        if n.type != "step":
            errors.append(
                FlowError(code="bad_node_type", message=f"A map may only hold step nodes, not '{n.type}'.", node_id=n.id)
            )
        elif n.inputs or n.outputs:
            errors.append(FlowError(code="ports_mismatch", message="Step nodes have no ports.", node_id=n.id))
    for e in flow.edges:
        if e.kind != "calls":
            errors.append(FlowError(code="bad_edge_kind", message="A map may only hold 'calls' edges.", edge_id=e.id))
        if e.sourceHandle or e.targetHandle:
            errors.append(FlowError(code="unknown_port", message="Calls edges have no port handles.", edge_id=e.id))
    return errors


# --------------------------------------------------------------------------- pipeline


def _validate_pipeline(flow: Flow, nodes: dict[str, Node]) -> list[FlowError]:
    errors: list[FlowError] = []

    for n in flow.nodes:
        if n.type not in PIPELINE_NODE_TYPES:
            errors.append(
                FlowError(
                    code="bad_node_type",
                    message=f"'{n.type}' nodes only exist in imported maps. Use 'Make runnable'.",
                    node_id=n.id,
                )
            )
        else:
            errors += _check_ports_match_settings(n)

    # edges: kind, ports, types, one edge per input
    taken: dict[tuple[str, str], str] = {}
    for e in flow.edges:
        if e.kind != "data":
            errors.append(
                FlowError(code="bad_edge_kind", message="A pipeline may only hold 'data' edges.", edge_id=e.id)
            )
            continue
        src, dst = nodes.get(e.source), nodes.get(e.target)
        if src is None or dst is None:
            continue  # already reported
        out_port = _find(src.outputs, e.sourceHandle)
        in_port = _find(dst.inputs, e.targetHandle)
        if out_port is None:
            errors.append(
                FlowError(
                    code="unknown_port",
                    message=f"Node '{src.id}' has no output port '{e.sourceHandle}'.",
                    edge_id=e.id,
                    node_id=src.id,
                    port=e.sourceHandle,
                )
            )
        if in_port is None:
            errors.append(
                FlowError(
                    code="unknown_port",
                    message=f"Node '{dst.id}' has no input port '{e.targetHandle}'.",
                    edge_id=e.id,
                    node_id=dst.id,
                    port=e.targetHandle,
                )
            )
        if out_port is None or in_port is None:
            continue
        if not port_compatible(out_port.type, in_port.type):
            errors.append(
                FlowError(
                    code="port_type",
                    message=f"Cannot connect {out_port.type} to {in_port.type}.",
                    edge_id=e.id,
                    node_id=dst.id,
                    port=in_port.name,
                )
            )
        key = (dst.id, in_port.name)
        if key in taken:
            errors.append(
                FlowError(
                    code="input_taken",
                    message=f"Input '{in_port.name}' already has an edge ('{taken[key]}').",
                    edge_id=e.id,
                    node_id=dst.id,
                    port=in_port.name,
                )
            )
        else:
            taken[key] = e.id

    for n in flow.nodes:
        for p in n.inputs:
            if p.required and (n.id, p.name) not in taken:
                errors.append(
                    FlowError(
                        code="input_missing",
                        message=f"Required input '{p.name}' is not connected.",
                        node_id=n.id,
                        port=p.name,
                    )
                )

    errors += _check_cycles(flow, nodes)

    types = {n.type for n in flow.nodes}
    if "input" not in types:
        errors.append(FlowError(code="missing_input_node", message="A pipeline needs at least one input node."))
    if "output" not in types:
        errors.append(FlowError(code="missing_output_node", message="A pipeline needs at least one output node."))
    return errors


def _find(ports: list[Port], name: str | None) -> Port | None:
    if name is None:
        return None
    return next((p for p in ports if p.name == name), None)


def _check_cycles(flow: Flow, nodes: dict[str, Node]) -> list[FlowError]:
    indeg: dict[str, int] = {nid: 0 for nid in nodes}
    out: dict[str, list[str]] = defaultdict(list)
    for e in flow.edges:
        if e.kind == "data" and e.source in nodes and e.target in nodes:
            out[e.source].append(e.target)
            indeg[e.target] += 1
    queue = deque(nid for nid, d in indeg.items() if d == 0)
    done = 0
    while queue:
        nid = queue.popleft()
        done += 1
        for t in out[nid]:
            indeg[t] -= 1
            if indeg[t] == 0:
                queue.append(t)
    if done == len(nodes):
        return []
    return [
        FlowError(code="cycle", message="This node is part of a loop. Loops are not supported.", node_id=nid)
        for nid, d in indeg.items()
        if d > 0
    ]


# --------------------------------------------------------------------------- ports vs settings


def _names(ports: list[Port]) -> list[str]:
    return [p.name for p in ports]


def _mismatch(n: Node, msg: str) -> FlowError:
    return FlowError(code="ports_mismatch", message=msg, node_id=n.id)


def _check_ports_match_settings(n: Node) -> list[FlowError]:
    errors: list[FlowError] = []
    match n:
        case InputNode():
            if n.inputs:
                errors.append(_mismatch(n, "Input nodes have no input ports."))
            want = [(f.name, f.type) for f in n.settings.fields]
            have = [(p.name, p.type) for p in n.outputs]
            if want != have:
                errors.append(_mismatch(n, "Output ports must match the input fields (same names, types and order)."))
        case PromptNode():
            try:
                variables = template_variables(n.settings.template, n.settings.system)
            except TemplateSyntaxError as exc:
                return [FlowError(code="bad_template", message=f"Template error: {exc.message}", node_id=n.id)]
            if set(_names(n.inputs)) != variables:
                errors.append(_mismatch(n, f"Input ports must be the template variables: {sorted(variables)}."))
            want_type = "messages" if n.settings.as_messages else "text"
            if [(p.name, p.type) for p in n.outputs] != [("prompt", want_type)]:
                errors.append(_mismatch(n, f"Prompt nodes have one output port 'prompt' of type {want_type}."))
        case LlmNode():
            if _names(n.inputs) != ["prompt"] or n.inputs[0].type not in ("text", "messages", "any"):
                errors.append(_mismatch(n, "LLM nodes have one input 'prompt' (text or messages)."))
            if [(p.name, p.type) for p in n.outputs] not in ([("text", "text"), ("raw", "json")], [("text", "text")]):
                errors.append(_mismatch(n, "LLM nodes output 'text' (text) and optionally 'raw' (json)."))
        case RetrieverNode():
            if _names(n.inputs) != ["query"]:
                errors.append(_mismatch(n, "Retriever nodes have one input 'query'."))
            if [(p.name, p.type) for p in n.outputs] != [("documents", "documents")]:
                errors.append(_mismatch(n, "Retriever nodes have one output 'documents'."))
        case HttpNode():
            s = n.settings
            try:
                variables = template_variables(s.url, s.body, *s.headers.values())
            except TemplateSyntaxError as exc:
                return [FlowError(code="bad_template", message=f"Template error: {exc.message}", node_id=n.id)]
            if set(_names(n.inputs)) != variables:
                errors.append(_mismatch(n, f"Input ports must be the template variables: {sorted(variables)}."))
            if [(p.name, p.type) for p in n.outputs] != [("body", "json"), ("status", "json")]:
                errors.append(_mismatch(n, "HTTP nodes output 'body' (json) and 'status' (json)."))
        case ConditionNode():
            if _names(n.inputs) != ["value"]:
                errors.append(_mismatch(n, "Condition nodes have one input 'value'."))
            if _names(n.outputs) != ["true", "false"]:
                errors.append(_mismatch(n, "Condition nodes have outputs 'true' and 'false'."))
        case OutputNode():
            if n.outputs:
                errors.append(_mismatch(n, "Output nodes have no output ports."))
            if _names(n.inputs) != list(n.settings.fields):
                errors.append(_mismatch(n, "Input ports must match the output fields (same names and order)."))
        case CodeNode():  # ports are free-form; settings must fit the mode
            s = n.settings
            if s.mode == "inline" and not s.code.strip():
                errors.append(FlowError(code="bad_settings", message="Inline code is empty.", node_id=n.id))
            if s.mode == "function" and s.function is None:
                errors.append(
                    FlowError(code="bad_settings", message="Function mode needs a function to call.", node_id=n.id)
                )
    return errors
