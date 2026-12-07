"""Output node: the engine collects what it returns into `run_finished.outputs`."""

from typing import Any

from pipelens.flow.schema import OutputNode
from pipelens.runner.context import RunContext


async def run(node: OutputNode, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    return dict(inputs)
