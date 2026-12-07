"""The child process of the code node. NOT a sandbox: it can do anything you can.

stdin:  one JSON request
    {"mode": "inline", "code": "...", "inputs": {...}}
    {"mode": "function", "root": "...", "module": "...", "qualname": "...", "inputs": {...}}
stdout: one JSON answer
    {"ok": true, "result": ...}
    {"ok": false, "message": "...", "detail": "<traceback>"}

Anything the user's code prints goes to stderr, so it cannot break the answer.
Only the standard library is imported here: an imported project may use its own
Python, which does not have pipelens installed.
"""

from __future__ import annotations

import asyncio
import dataclasses
import importlib
import inspect
import json
import os
import sys
import traceback
from typing import Any


def run_inline(code: str, inputs: dict[str, Any]) -> Any:
    """Run the source with the inputs as variables. The result is the `outputs` dict."""
    namespace = {"__name__": "code_node", **inputs}
    exec(compile(code, "<code node>", "exec"), namespace)
    outputs = namespace.get("outputs")
    if not isinstance(outputs, dict):
        raise ValueError("Your code must assign a dict to `outputs`.")
    return outputs


def find_function(module: Any, qualname: str) -> Any:
    """Resolve "func" or "Class.method". Plain methods get an instance made with no arguments."""
    owner, target = None, module
    for part in qualname.split("."):
        owner, target = target, getattr(target, part)
    name = qualname.rsplit(".", 1)[-1]
    if inspect.isclass(owner) and inspect.isfunction(inspect.getattr_static(owner, name)):
        return getattr(owner(), name)
    return target


def run_function(root: str, module: str, qualname: str, inputs: dict[str, Any]) -> Any:
    sys.path.insert(0, root)
    function = find_function(importlib.import_module(module), qualname)
    result = function(**inputs)
    if inspect.iscoroutine(result):
        result = asyncio.run(result)
    return result


def to_json_value(value: Any) -> Any:
    """Called by json for types it does not know."""
    if hasattr(value, "model_dump"):  # Pydantic models
        return value.model_dump(mode="json")
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    raise TypeError(f"A {type(value).__name__} cannot be turned into JSON.")


def handle(request: dict[str, Any]) -> str:
    """Run the request and return the answer as a JSON string."""
    try:
        if request["mode"] == "inline":
            result = run_inline(request["code"], request["inputs"])
        else:
            result = run_function(request["root"], request["module"], request["qualname"], request["inputs"])
        return json.dumps({"ok": True, "result": result}, default=to_json_value, allow_nan=False)
    except BaseException as exc:  # also SystemExit: always answer
        message = f"{type(exc).__name__}: {exc}"
        if isinstance(exc, ModuleNotFoundError) and request["mode"] == "function":
            message += " — install it in pipelens' .venv or set this import's python path"
        return json.dumps({"ok": False, "message": message, "detail": traceback.format_exc()})


def main() -> None:
    request = json.loads(sys.stdin.buffer.read())
    answer_fd = os.dup(1)  # keep the real stdout for the answer
    os.dup2(2, 1)  # everything else written to stdout goes to stderr
    sys.stdout = sys.stderr
    answer = handle(request)
    with os.fdopen(answer_fd, "wb") as out:
        out.write(answer.encode())


if __name__ == "__main__":
    main()
