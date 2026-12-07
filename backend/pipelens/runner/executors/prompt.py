"""Prompt node: fill a template, as plain text or as chat messages."""

from typing import Any

from pipelens.flow.schema import PromptNode
from pipelens.runner.context import RunContext
from pipelens.runner.executors.templates import render, template_values


async def run(node: PromptNode, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    values = template_values(node, inputs)
    user = render(node.settings.template, values)
    if not node.settings.as_messages:
        return {"prompt": user}
    messages = [{"role": "user", "content": user}]
    system = render(node.settings.system, values)
    if system:
        messages.insert(0, {"role": "system", "content": system})
    return {"prompt": messages}
