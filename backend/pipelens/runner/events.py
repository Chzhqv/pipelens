"""Run events (PLAN.md section 3.3).

The runner saves each event to SQLite and pushes it on the run's WebSocket.
Exported to schema/run-events.schema.json so the frontend can be built against
fake events before the runner exists.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, RootModel


class _Event(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    seq: int = Field(ge=1, description="1, 2, 3... per run. Reconnect with ?after_seq=N to replay.")
    ts: float = Field(description="Unix time in seconds.")


ErrorKind = Literal["validation", "timeout", "llm", "http", "code", "cost_cap", "cancelled", "internal"]
RunStatus = Literal["succeeded", "failed", "cancelled"]


class ErrorInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ErrorKind
    message: str
    detail: str | None = Field(default=None, description="Traceback or response body, if any.")


class RunStarted(_Event):
    type: Literal["run_started"]
    flow_id: str


class NodeStarted(_Event):
    type: Literal["node_started"]
    node_id: str


class NodeLog(_Event):
    type: Literal["node_log"]
    node_id: str
    message: str


class NodeToken(_Event):
    type: Literal["node_token"]
    node_id: str
    text: str


class NodeFinished(_Event):
    type: Literal["node_finished"]
    node_id: str
    outputs_preview: dict[str, Any] = Field(description="Output values, long strings cut to ~2,000 chars.")
    duration_ms: int = Field(ge=0)
    tokens: int | None = None
    cost_usd: float | None = None


class NodeSkipped(_Event):
    type: Literal["node_skipped"]
    node_id: str
    reason: Literal["branch_not_taken", "upstream_failed", "cancelled"]


class NodeFailed(_Event):
    type: Literal["node_failed"]
    node_id: str
    error: ErrorInfo


class RunFinished(_Event):
    type: Literal["run_finished"]
    status: RunStatus
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: ErrorInfo | None = None
    cost_usd: float = 0


RunEvent = Annotated[
    Union[RunStarted, NodeStarted, NodeLog, NodeToken, NodeFinished, NodeSkipped, NodeFailed, RunFinished],
    Field(discriminator="type"),
]


class RunEventMessage(RootModel[RunEvent]):
    """One message on the run WebSocket."""
