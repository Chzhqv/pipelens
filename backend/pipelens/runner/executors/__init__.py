"""Node executors, one file per node type (PLAN.md section 3.2)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

# async def run(node, inputs, ctx) -> {output_port_name: value}
Executor = Callable[[Any, dict[str, Any], Any], Awaitable[dict[str, Any]]]

EXECUTORS: dict[str, Executor] = {}
