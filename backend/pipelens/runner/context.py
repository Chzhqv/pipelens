"""What an executor gets besides its node and inputs."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from pipelens.config import Settings
from pipelens.runner.errors import NodeError
from pipelens.runner.recorder import RunRecorder


def _dollars(amount: float) -> str:
    """At least cents, and enough decimals for the tiny cost of one LLM call."""
    whole, decimals = f"{amount:.10f}".split(".")
    return f"${whole}.{decimals.rstrip('0').ljust(2, '0')}"


@dataclass
class RunCost:
    """LLM money spent by one run, shared by all its nodes."""

    cap_usd: float
    total_usd: float = 0.0


@dataclass
class RunContext:
    """One per node execution."""

    run_id: str
    node_id: str
    settings: Settings
    run_inputs: dict[str, Any]
    recorder: RunRecorder
    run_cost: RunCost
    cancel_requested: asyncio.Event
    tokens: int | None = None  # reported in node_finished
    cost_usd: float | None = None  # reported in node_finished

    def emit(self, event_type: str, **fields: Any) -> None:
        """Send an event about this node."""
        self.recorder.emit(event_type, node_id=self.node_id, **fields)

    def log(self, message: str) -> None:
        self.emit("node_log", message=message)

    def token(self, text: str) -> None:
        self.emit("node_token", text=text)

    @property
    def cancelled(self) -> bool:
        return self.cancel_requested.is_set()

    def add_usage(self, tokens: int | None, cost_usd: float | None) -> None:
        """Record LLM usage. Raises NodeError("cost_cap") once the run is over its cap."""
        if tokens is not None:
            self.tokens = (self.tokens or 0) + tokens
        if cost_usd is None:
            return
        self.cost_usd = (self.cost_usd or 0) + cost_usd
        self.run_cost.total_usd += cost_usd
        if self.run_cost.total_usd > self.run_cost.cap_usd:
            spent, cap = _dollars(self.run_cost.total_usd), _dollars(self.run_cost.cap_usd)
            raise NodeError("cost_cap", f"Run cost is over the cap: {spent} > cap {cap}.")
