"""'Make runnable': turn chosen steps of a map into a new pipeline.

    llm_call          -> a prompt node and an llm node, joined by one edge.
                         The model is always DEFAULT_MODEL (pipelens calls models
                         through its own LLM provider, not the code's client);
                         the code's model goes in the notes.
    http_call         -> an http node
    function / entry  -> a code node that calls the function

An input node and an output node are added. Nothing else is wired: parsing
cannot know where the data goes, so the user connects it. Everything is filled
in from the stored facts, never from the LLM.
"""

from __future__ import annotations

import keyword
import re
import uuid
from collections import deque

from jinja2.exceptions import TemplateSyntaxError

from pipelens.flow.schema import (
    DEFAULT_MODEL,
    CodeNode,
    CodeSettings,
    Edge,
    Flow,
    FlowMeta,
    FunctionRef,
    HttpNode,
    HttpSettings,
    InputField,
    InputNode,
    InputSettings,
    LlmNode,
    LlmSettings,
    Node,
    OutputNode,
    OutputSettings,
    Port,
    Position,
    PromptNode,
    PromptSettings,
    StepNode,
)
from pipelens.flow.validate import template_variables
from pipelens.importer.facts import ExternalCall, FactGraph, FunctionFact

COLUMN_WIDTH = 300
HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
PORT_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


LANGUAGE_NAMES = {"typescript": "TypeScript", "javascript": "JavaScript", "go": "Go", "java": "Java", "rust": "Rust"}


class UnknownSteps(ValueError):
    """Some chosen ids are not steps of this map."""


class NotRunnable(ValueError):
    """A chosen step is code that pipelens cannot run (only Python code can become a code node)."""


def not_runnable_text(language: str) -> str:
    """The same words as the UI: 'TypeScript code cannot run in pipelens yet. ...'"""
    name = LANGUAGE_NAMES.get(language, language.capitalize())
    return f"{name} code cannot run in pipelens yet. Only its LLM and HTTP calls can be made runnable."


def make_runnable(map_flow: Flow, graph: FactGraph, step_ids: list[str]) -> Flow:
    """A new pipeline from the chosen steps, in the map's left-to-right order."""
    steps = _chosen_steps(map_flow, step_ids)
    for step in steps:  # check all before building anything
        if step.settings.kind in ("function", "entry") and step.settings.language != "python":
            raise NotRunnable(not_runnable_text(step.settings.language))
    builder = _Builder(graph, map_flow.meta.import_id)
    nodes: list[Node] = [_input_node()]
    edges: list[Edge] = []
    for step in steps:
        made = builder.nodes_for(step)
        if len(made) == 2:  # prompt -> llm: the only edge we can be sure of
            edges.append(
                Edge(
                    id=f"e_{step.id}",
                    source=made[0].id,
                    sourceHandle="prompt",
                    target=made[1].id,
                    targetHandle="prompt",
                )
            )
        nodes += made
    nodes.append(_output_node())
    for column, node in enumerate(nodes):
        node.position = Position(x=column * COLUMN_WIDTH, y=0)
    return Flow(
        id=f"flow_{uuid.uuid4().hex[:12]}",
        name=f"{map_flow.name[:185]} (runnable)",
        description=f"Made from the map of {map_flow.name}. Connect the inputs, then run.",
        nodes=nodes,
        edges=edges,
        meta=FlowMeta(mode="pipeline", origin="import", import_id=map_flow.meta.import_id),
    )


def _chosen_steps(map_flow: Flow, step_ids: list[str]) -> list[StepNode]:
    steps = {node.id: node for node in map_flow.nodes if isinstance(node, StepNode)}
    unknown = [i for i in step_ids if i not in steps]
    if unknown or not step_ids:
        raise UnknownSteps(f"Not steps of this map: {', '.join(unknown) or '(none chosen)'}")
    chosen = [steps[i] for i in dict.fromkeys(step_ids)]
    return sorted(chosen, key=lambda s: (s.position.x, s.position.y))


def _input_node() -> InputNode:
    return InputNode(
        id="input",
        type="input",
        label="Input",
        position=Position(x=0, y=0),
        outputs=[Port(name="input", type="text")],
        settings=InputSettings(fields=[InputField(name="input", type="text", default="")]),
    )


def _output_node() -> OutputNode:
    return OutputNode(
        id="output",
        type="output",
        label="Output",
        position=Position(x=0, y=0),
        inputs=[Port(name="result", type="any")],
        settings=OutputSettings(fields=["result"]),
    )


def call_order(graph: FactGraph) -> dict[str, int]:
    """Function id -> place in a breadth-first walk of the calls, starting at the roots."""
    callees: dict[str, list[str]] = {}
    for edge in graph.edges:
        callees.setdefault(edge.caller, []).append(edge.callee)
    queue = deque(root.function for root in graph.roots)
    order: dict[str, int] = {function: place for place, function in enumerate(queue)}
    while queue:
        for callee in callees.get(queue.popleft(), []):
            if callee not in order:
                order[callee] = len(order)
                queue.append(callee)
    return order


class _Builder:
    """Makes the node(s) of one step."""

    def __init__(self, graph: FactGraph, import_id: str):
        self.import_id = import_id
        self.functions = {f.id: f for f in graph.functions}
        self.calls = {c.id: c for c in graph.external_calls}
        self.order = call_order(graph)

    def nodes_for(self, step: StepNode) -> list[Node]:
        members = [self.functions[i] for i in step.settings.fact_ids if i in self.functions]
        members.sort(key=lambda f: self.order.get(f.id, len(self.order)))
        kind = step.settings.kind
        if kind in ("llm_call", "http_call"):
            # The same call the map's llm_hint came from: the step's first of this kind.
            calls = [self.calls[i] for i in step.settings.fact_ids if i in self.calls]
            calls = [c for c in calls if c.kind == kind]
            notes = self._call_notes(calls, members)
            if kind == "llm_call":
                return self._llm_pair(step, calls[0], notes)
            return [self._http_node(step, calls[0], notes)]
        return [self._code_node(step, members)]

    def _call_notes(self, calls: list[ExternalCall], members: list[FunctionFact]) -> list[str]:
        call = calls[0]
        name = self.functions[call.function].qualname
        notes = [f"Prefilled from the {call.library} call in {name} ({call.file}:{call.line})."]
        if len(calls) > 1:
            notes.append(f"This step makes {len(calls)} such calls; only the first one is used.")
        if len(members) > 1:
            names = ", ".join(f.qualname for f in members)
            notes.append(f"This step groups {len(members)} functions ({names}). Their other code is not run here.")
        return notes

    def _common(self, step: StepNode, node_id: str, label: str, notes: list[str]) -> dict:
        """The fields every new node shares."""
        return {
            "id": node_id,
            "label": label[:200],
            "position": Position(x=0, y=0),
            "source_refs": [ref.model_copy() for ref in step.source_refs],
            "notes": "\n".join(notes),
        }

    # ---- llm

    def _llm_pair(self, step: StepNode, call: ExternalCall, notes: list[str]) -> list[Node]:
        if "embedding" in call.api:
            notes = notes + ["This was an embeddings call. pipelens has no embeddings node yet."]
        elif model := call.kwargs.get("model"):
            notes = notes + [
                f"The code used {model}; change the model here if you want it "
                "(with Claude Code: haiku, sonnet, opus or a claude-... name; "
                "with OpenRouter: e.g. openrouter/openai/gpt-4o-mini)."
            ]
        function = self.functions[call.function]
        template, system = _prompt_texts(call.kwargs, _parameters(function))
        prompt = PromptNode(
            type="prompt",
            inputs=[Port(name=n, type="any") for n in _variables_in_order(template, system)],
            outputs=[Port(name="prompt", type="messages")],
            settings=PromptSettings(template=template, system=system, as_messages=True),
            **self._common(step, f"{step.id}_prompt", f"{step.label} (prompt)", notes),
        )
        llm = LlmNode(
            type="llm",
            inputs=[Port(name="prompt", type="messages")],
            outputs=[Port(name="text", type="text"), Port(name="raw", type="json", required=False)],
            settings=_llm_settings(call.kwargs),
            **self._common(step, f"{step.id}_llm", step.label, notes),
        )
        return [prompt, llm]

    # ---- http

    def _http_node(self, step: StepNode, call: ExternalCall, notes: list[str]) -> HttpNode:
        method = call.kwargs.get("method", "GET")
        if method not in HTTP_METHODS:
            notes = notes + [f"The code uses {method}, which this node cannot send. Check the method."]
            method = "GET"
        url = _as_template(call.kwargs.get("url", "")) or "{{ url }}"
        return HttpNode(
            type="http",
            inputs=[Port(name=n, type="any") for n in _variables_in_order(url)],
            outputs=[Port(name="body", type="json"), Port(name="status", type="json")],
            settings=HttpSettings(method=method, url=url),
            **self._common(step, f"{step.id}_http", step.label, notes),
        )

    # ---- code

    def _code_node(self, step: StepNode, members: list[FunctionFact]) -> CodeNode:
        function = members[0]
        notes = []
        if len(members) > 1:
            names = ", ".join(f.qualname for f in members)
            notes.append(
                f"This step groups {len(members)} functions ({names}). "
                f"This node calls only {function.qualname}, the first one reached from the entry point."
            )
        parameters = _parameters(function)
        skipped = [a for a in function.args if not PORT_NAME.match(a)]  # *args, **kwargs, odd names
        if skipped:
            notes.append(f"No port was made for: {', '.join(skipped)}.")
        return CodeNode(
            type="code",
            inputs=[Port(name=n, type="any", required=n not in function.optional_args) for n in parameters],
            outputs=[Port(name="result", type="any")],
            settings=CodeSettings(
                mode="function",
                function=FunctionRef(import_id=self.import_id, module=function.module, qualname=function.qualname),
                env=[],  # no server variables (so no API keys) until the user lists them
            ),
            **self._common(step, f"{step.id}_code", step.label, notes),
        )


def _parameters(function: FunctionFact) -> list[str]:
    """Parameter names that can be ports: no self/cls, *args or **kwargs."""
    args = function.args
    if function.kind == "method" and args[:1] in (["self"], ["cls"]):
        args = args[1:]
    return [a for a in args if PORT_NAME.match(a)]


def _llm_settings(kwargs: dict[str, str]) -> LlmSettings:
    """DEFAULT_MODEL, plus the temperature and token limit written in the code."""
    values: dict = {"model": DEFAULT_MODEL}
    temperature = _number(kwargs.get("temperature"), float)
    if temperature is not None and 0 <= temperature <= 2:
        values["temperature"] = temperature
    max_tokens = _number(kwargs.get("max_tokens", kwargs.get("maxTokens")), int)  # maxTokens: the JS spelling
    if max_tokens is not None and max_tokens >= 1:
        values["max_tokens"] = max_tokens
    return LlmSettings(**values)


def _number(text: str | None, kind: type) -> float | int | None:
    try:
        return None if text is None else kind(text)
    except ValueError:
        return None


def _as_template(text: str) -> str:
    """Literal text as a Jinja2 template that renders to exactly that text."""
    if not any(mark in text for mark in ("{{", "{%", "{#")):
        return text
    if "endraw" in text:
        return ""  # cannot be quoted safely: leave it for the user
    return "{% raw %}" + text + "{% endraw %}"


def _prompt_texts(kwargs: dict[str, str], parameters: list[str]) -> tuple[str, str]:
    """(user template, system template). Without a literal prompt: one variable per parameter."""
    system = _as_template(kwargs.get("system") or kwargs.get("instructions") or "")
    literal = _as_template(kwargs.get("prompt") or kwargs.get("input") or "")
    if literal:
        return literal, system
    names = [n for n in parameters if not keyword.iskeyword(n)]
    template = "\n\n".join(f"{{{{ {n} }}}}" for n in names)
    try:
        usable = bool(template_variables(template))
    except TemplateSyntaxError:  # a parameter name that means something to Jinja
        usable = False
    return (template if usable else "{{ input }}"), system


def _variables_in_order(*templates: str) -> list[str]:
    """The template variables, in the order they first appear."""
    names = template_variables(*templates)
    text = "\n".join(templates)
    return sorted(names, key=lambda n: (text.find(n), n))
