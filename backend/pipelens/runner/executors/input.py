"""Input node: each field's value from the run, else its default."""

from typing import Any

from pipelens.flow.schema import InputNode
from pipelens.runner.context import RunContext


async def run(node: InputNode, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    return {f.name: ctx.run_inputs.get(f.name, f.default) for f in node.settings.fields}
