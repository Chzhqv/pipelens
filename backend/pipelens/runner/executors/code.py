"""Code node: run Python in a separate process. There is NO sandbox.

The process does not inherit the server's environment, so API keys are not
handed to it. It gets `BASE_ENV` plus the variables the node lists in `env`.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from pipelens.flow.schema import CodeNode
from pipelens.runner import code_host
from pipelens.runner.context import RunContext
from pipelens.runner.errors import NodeError
from pipelens.runner.process import ProcessResult, run_process
from pipelens.runner.projects import find_project


BASE_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "PYTHONIOENCODING", "TMPDIR")


def child_environment(listed: list[str]) -> dict[str, str]:
    """The base variables and the listed ones, as far as the server has them."""
    return {name: os.environ[name] for name in (*BASE_ENV, *listed) if name in os.environ}


def build_job(node: CodeNode, inputs: dict[str, Any], ctx: RunContext) -> tuple[list[str], dict[str, Any]]:
    """The command to start and the request to send it."""
    command = [sys.executable, "-I", "-m", "pipelens.runner.code_host"]
    if node.settings.mode == "inline":
        return command, {"mode": "inline", "code": node.settings.code, "inputs": inputs}
    function = node.settings.function
    project = find_project(ctx.settings, function.import_id)
    if project.python_path:  # that Python has no pipelens, so start the file itself
        command = [project.python_path, "-I", str(Path(code_host.__file__))]
    request = {
        "mode": "function",
        "root": str(project.root),
        "module": function.module,
        "qualname": function.qualname,
        "inputs": inputs,
    }
    return command, request


def read_answer(result: ProcessResult, timeout_s: float) -> Any:
    """The code's result, or a NodeError saying what went wrong."""
    stderr = result.stderr.decode(errors="replace")
    if result.timed_out:
        raise NodeError("timeout", f"Code was stopped after {timeout_s:g} s.", stderr or None)
    if result.truncated:
        raise NodeError("code", "The code's output is too large.")
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        message = f"The code process ended without a result (exit code {result.exit_code})."
        raise NodeError("code", message, stderr or None) from None
    if not answer["ok"]:
        raise NodeError("code", answer["message"], answer["detail"])
    return answer["result"]


def to_outputs(node: CodeNode, result: Any) -> dict[str, Any]:
    """Match the result to the node's output ports.

    Inline code returns a dict of outputs. A function with one output port gives
    its return value to that port; with several ports it must return a dict.
    """
    ports = node.outputs
    if node.settings.mode == "function" and len(ports) == 1:
        return {ports[0].name: result}
    if node.settings.mode == "function" and not ports:
        return {}
    if not isinstance(result, dict):
        raise NodeError("code", f"Expected a dict with keys {[p.name for p in ports]}.")
    missing = [p.name for p in ports if p.required and p.name not in result]
    if missing:
        raise NodeError("code", f"The code did not set these outputs: {', '.join(missing)}.")
    return {p.name: result[p.name] for p in ports if p.name in result}


async def run(node: CodeNode, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    command, request = build_job(node, inputs, ctx)
    timeout_s = node.settings.timeout_s
    try:
        env = child_environment(node.settings.env)
        result = await run_process(command, json.dumps(request).encode(), timeout_s, env)
    except OSError as exc:
        raise NodeError("code", f"Could not start Python: {exc}") from exc
    if printed := result.stderr.decode(errors="replace").strip():
        ctx.log(printed)
    return to_outputs(node, read_answer(result, timeout_s))
