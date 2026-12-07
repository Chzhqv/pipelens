"""Jinja2 rendering shared by the prompt and http nodes."""

from __future__ import annotations

import json
from typing import Any

from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from pipelens.flow.schema import Node
from pipelens.runner.errors import NodeError


def _to_text(value: Any) -> Any:
    """Write dicts and lists as JSON instead of Python syntax."""
    if isinstance(value, (dict, list, bool)) or value is None:
        return json.dumps(value, ensure_ascii=False)
    return value


_env = SandboxedEnvironment(finalize=_to_text, undefined=StrictUndefined, keep_trailing_newline=True)


def template_values(node: Node, inputs: dict[str, Any]) -> dict[str, Any]:
    """The inputs, with "" for optional ports that got nothing."""
    return {**{port.name: "" for port in node.inputs}, **inputs}


def render(template: str, values: dict[str, Any]) -> str:
    try:
        return _env.from_string(template).render(values)
    except Exception as exc:  # template code can raise almost anything
        raise NodeError("validation", f"Template error: {exc}") from exc
