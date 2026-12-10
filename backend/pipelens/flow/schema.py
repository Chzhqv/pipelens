"""The pipelens flow format.

This file is the single source of truth. Builder, importer and runner all use
these models. `python -m pipelens.flow.export` writes them as JSON Schema to
`schema/flow.schema.json`, and the frontend generates TypeScript from that.

Rules about the *graph* (ports exist, no cycles, ...) live in `validate.py`,
not here. These models only describe the *shape* of a flow file.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer

SCHEMA_VERSION = 1
DEFAULT_MODEL = "claude-haiku-5-5"
DEFAULT_COST_CAP_USD = 0.50

Id = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.\-]+$")]
EnvVarName = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
PortName = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]

PortType = Literal["text", "json", "messages", "documents", "bool", "any"]
"""Data types a port can carry. See `validate.PORT_COMPAT` for what connects to what."""


class Model(BaseModel):
    """Base for every flow model: unknown fields are an error."""

    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- parts


class Port(Model):
    name: PortName
    type: PortType = "any"
    required: bool = True


class SourceRef(Model):
    """Where in an imported project a node came from."""

    file: str = Field(description="Path relative to the imported project root.")
    line: int = Field(ge=1, description="First line, 1-based.")
    end_line: int = Field(ge=1, description="Last line, inclusive.")
    symbol: str | None = Field(default=None, description='Qualified name, e.g. "answer.build_reply".')


class Position(Model):
    x: float
    y: float


class NodeBase(Model):
    id: Id
    label: str = Field(max_length=200)
    position: Position
    inputs: list[Port] = Field(default_factory=list)
    outputs: list[Port] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)
    notes: str = ""


# --------------------------------------------------------------------------- node settings


class InputField(Model):
    name: PortName
    type: PortType = "text"
    default: Any = None
    description: str = ""


class InputSettings(Model):
    fields: list[InputField] = Field(min_length=1)


class PromptSettings(Model):
    template: str = Field(description="Jinja2 template. Each {{ variable }} becomes an input port.")
    system: str = Field(default="", description="Optional system message (only used when as_messages).")
    as_messages: bool = Field(default=False, description="Output chat messages instead of plain text.")


class LlmSettings(Model):
    model: str = Field(default=DEFAULT_MODEL, description="Model name. Claude Code: haiku, sonnet, opus, fable or a claude-... name. OpenRouter: a LiteLLM name (a bare claude-... name is translated).")
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1)
    json_mode: bool = False
    retries: int = Field(default=1, ge=0, le=5)
    timeout_s: float = Field(default=60, gt=0, le=600)


class RetrieverSettings(Model):
    collection: str = Field(min_length=1)
    top_k: int = Field(default=4, ge=1, le=50)


class HttpSettings(Model):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    url: str = Field(min_length=1, description="Jinja2 template.")
    headers: dict[str, str] = Field(default_factory=dict, description="Values are Jinja2 templates.")
    body: str = Field(default="", description="Jinja2 template. Sent as-is (JSON if it parses).")
    retries: int = Field(default=1, ge=0, le=5)
    timeout_s: float = Field(default=30, gt=0, le=600)


class FunctionRef(Model):
    """A function inside an imported project."""

    import_id: Id
    module: str = Field(min_length=1, description='Dotted module path, e.g. "support_bot.classify".')
    qualname: str = Field(min_length=1, description='e.g. "classify_ticket" or "Bot.reply".')


class CodeSettings(Model):
    mode: Literal["inline", "function"] = "inline"
    code: str = Field(
        default="",
        description="inline mode: Python source. Inputs are variables; assign outputs in a dict named `outputs`.",
    )
    function: FunctionRef | None = Field(default=None, description="function mode: what to call.")
    env: list[EnvVarName] = Field(
        default_factory=list,
        description="Names of server environment variables this node may read. Nothing else is passed "
        "(besides a minimal PATH/HOME/LANG), so API keys stay hidden unless listed here.",
    )
    timeout_s: float = Field(default=10, gt=0, le=600)


ConditionOp = Literal["==", "!=", ">", "<", ">=", "<=", "contains", "matches", "exists"]


class ConditionRule(Model):
    path: str = Field(default="", description='Dotted path into the value, e.g. "label" or "items.0". Empty = whole value.')
    op: ConditionOp
    value: Any = None


class ConditionSettings(Model):
    rules: list[ConditionRule] = Field(min_length=1)
    combine: Literal["all", "any"] = "all"


class OutputSettings(Model):
    fields: list[PortName] = Field(min_length=1)


StepKind = Literal["entry", "function", "llm_call", "http_call"]
StepLanguage = Literal["python", "typescript", "javascript", "go", "java", "rust"]


class StepSettings(Model):
    """Map-only node made by the importer. Never runs."""

    kind: StepKind
    summary: str = ""
    fact_ids: list[str] = Field(default_factory=list)
    llm_hint: dict[str, str] = Field(
        default_factory=dict, description='Literal args found by parsing, e.g. {"model": "gpt-4o-mini"}.'
    )
    language: StepLanguage = Field(default="python", description="The language of the step's code (by file extension).")
    unresolved_calls: int = Field(
        default=0, ge=0, description="Calls in the step's code that parsing could not follow (no arrow is drawn)."
    )

    @model_serializer(mode="wrap")
    def _leave_out_defaults(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """`language` and `unresolved_calls` are written only when they say something, so maps of
        Python code keep the same bytes as before these fields existed."""
        data = handler(self)
        if data.get("language") == "python":
            data.pop("language")
        if data.get("unresolved_calls") == 0:
            data.pop("unresolved_calls")
        return data


# --------------------------------------------------------------------------- nodes


class InputNode(NodeBase):
    type: Literal["input"]
    settings: InputSettings


class PromptNode(NodeBase):
    type: Literal["prompt"]
    settings: PromptSettings


class LlmNode(NodeBase):
    type: Literal["llm"]
    settings: LlmSettings = Field(default_factory=LlmSettings)


class RetrieverNode(NodeBase):
    type: Literal["retriever"]
    settings: RetrieverSettings


class HttpNode(NodeBase):
    type: Literal["http"]
    settings: HttpSettings


class CodeNode(NodeBase):
    type: Literal["code"]
    settings: CodeSettings


class ConditionNode(NodeBase):
    type: Literal["condition"]
    settings: ConditionSettings


class OutputNode(NodeBase):
    type: Literal["output"]
    settings: OutputSettings


class StepNode(NodeBase):
    type: Literal["step"]
    settings: StepSettings


Node = Annotated[
    Union[
        InputNode,
        PromptNode,
        LlmNode,
        RetrieverNode,
        HttpNode,
        CodeNode,
        ConditionNode,
        OutputNode,
        StepNode,
    ],
    Field(discriminator="type"),
]

NodeType = Literal["input", "prompt", "llm", "retriever", "http", "code", "condition", "output", "step"]
PIPELINE_NODE_TYPES: frozenset[str] = frozenset(
    {"input", "prompt", "llm", "retriever", "http", "code", "condition", "output"}
)


# --------------------------------------------------------------------------- edges and flow


class Edge(Model):
    id: Id
    kind: Literal["data", "calls"] = Field(
        default="data",
        description='"data": a value flows from sourceHandle to targetHandle (pipelines). '
        '"calls": source calls target, no value flows (imported maps).',
    )
    source: Id
    sourceHandle: PortName | None = Field(default=None, description="Output port name (data edges only).")
    target: Id
    targetHandle: PortName | None = Field(default=None, description="Input port name (data edges only).")
    confidence: Literal["exact", "likely", "unknown"] = Field(
        default="exact", description="How sure the importer is about a calls edge."
    )


class FlowMeta(Model):
    mode: Literal["pipeline", "map"] = Field(
        default="pipeline",
        description='"pipeline": editable and runnable. "map": read-only import result.',
    )
    origin: Literal["builder", "import"] = "builder"
    import_id: Id | None = None
    best_guess: bool = Field(default=False, description="True for imported flows: the UI shows a warning banner.")


class FlowSettings(Model):
    cost_cap_usd: float = Field(default=DEFAULT_COST_CAP_USD, ge=0, description="Run stops when LLM cost passes this.")
    max_parallel: int = Field(default=4, ge=1, le=32)


class Flow(Model):
    """A pipeline (runnable) or a map (read-only import result)."""

    schema_version: Literal[1] = SCHEMA_VERSION
    id: Id
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    nodes: list[Node]
    edges: list[Edge] = Field(default_factory=list)
    meta: FlowMeta = Field(default_factory=FlowMeta)
    settings: FlowSettings = Field(default_factory=FlowSettings)
