"""Node executors, one file per node type (PLAN.md section 3.2).

Each one is `async def run(node, inputs, ctx) -> {output_port_name: value}`.
`inputs` holds a value for every input port that got one.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from pipelens.runner.executors import code, condition, http, input, llm, output, prompt, retriever

Executor = Callable[[Any, dict[str, Any], Any], Awaitable[dict[str, Any]]]

EXECUTORS: dict[str, Executor] = {
    "input": input.run,
    "prompt": prompt.run,
    "llm": llm.run,
    "retriever": retriever.run,
    "http": http.run,
    "code": code.run,
    "condition": condition.run,
    "output": output.run,
}
