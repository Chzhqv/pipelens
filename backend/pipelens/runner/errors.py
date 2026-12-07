"""Errors the runner and executors raise."""

from __future__ import annotations

from pipelens.flow.validate import FlowError
from pipelens.runner.events import ErrorKind


class NodeError(Exception):
    """A node failed in an expected way. Becomes the `error` of a `node_failed` event."""

    def __init__(self, kind: ErrorKind, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.detail = detail


class FlowRefused(Exception):
    """The flow cannot run. `errors` says why."""

    def __init__(self, errors: list[FlowError]) -> None:
        super().__init__("; ".join(e.message for e in errors))
        self.errors = errors
