"""Runs one flow (PLAN.md section 3).

- A node is ready when every node feeding it has finished or been skipped.
- Ready nodes run in parallel, up to `flow.settings.max_parallel`.
- An output port an executor does not return is a dead branch (the condition node
  uses this). Nodes that cannot run without it are skipped, and so on downstream.
- Fail fast: the first failed node stops the run.
"""

from __future__ import annotations

import asyncio
import json
import time
import traceback
from typing import Any

from pydantic import ValidationError

from pipelens.config import Settings
from pipelens.flow.migrate import MigrationError, load_flow
from pipelens.flow.schema import Flow, InputNode, Node
from pipelens.flow.validate import FlowError, validate_flow
from pipelens.runner.context import RunContext, RunCost
from pipelens.runner.errors import FlowRefused, NodeError
from pipelens.runner.events import ErrorInfo
from pipelens.runner.executors import Executor
from pipelens.runner.preview import preview
from pipelens.runner.recorder import RunRecorder

# --------------------------------------------------------------------------- before a run


def parse_flow(data: dict[str, Any]) -> Flow:
    """Migrate and parse a flow. Raises FlowRefused if its shape is wrong."""
    try:
        return load_flow(data)
    except MigrationError as exc:
        raise FlowRefused([FlowError(code="bad_settings", message=str(exc))]) from exc
    except ValidationError as exc:
        errors = [
            FlowError(code="bad_settings", message=f"{'.'.join(map(str, e['loc']))}: {e['msg']}")
            for e in exc.errors()
        ]
        raise FlowRefused(errors) from exc


def check_runnable(flow: Flow, run_inputs: dict[str, Any]) -> None:
    """Raise FlowRefused for a map, an invalid graph or a missing run input."""
    if flow.meta.mode != "pipeline":
        message = "Only pipeline flows can run. This is a read-only map: use 'Make runnable'."
        raise FlowRefused([FlowError(code="bad_settings", message=message)])
    errors = validate_flow(flow) or _missing_inputs(flow, run_inputs)
    if errors:
        raise FlowRefused(errors)


def _missing_inputs(flow: Flow, run_inputs: dict[str, Any]) -> list[FlowError]:
    return [
        FlowError(
            code="input_missing",
            message=f"Run input '{field.name}' has no value and no default.",
            node_id=node.id,
            port=field.name,
        )
        for node in flow.nodes
        if isinstance(node, InputNode)
        for field in node.settings.fields
        if field.name not in run_inputs and field.default is None
    ]


# --------------------------------------------------------------------------- the run


class FlowRun:
    """The state of one run. `flow` must have passed `check_runnable`."""

    def __init__(
        self,
        flow: Flow,
        run_inputs: dict[str, Any],
        settings: Settings,
        recorder: RunRecorder,
        executors: dict[str, Executor],
    ) -> None:
        self.flow = flow
        self.run_inputs = run_inputs
        self.settings = settings
        self.recorder = recorder
        self.executors = executors
        self.cost = RunCost(cap_usd=flow.settings.cost_cap_usd)
        self.cancel_requested = asyncio.Event()

        self.waiting: list[Node] = list(flow.nodes)
        self.running: dict[asyncio.Task, tuple[Node, RunContext]] = {}
        self.values: dict[str, dict[str, Any]] = {}  # node id -> its outputs
        self.skipped: set[str] = set()
        self.outputs: dict[str, Any] = {}  # collected from output nodes
        self.error: ErrorInfo | None = None

    def cancel(self) -> None:
        self.cancel_requested.set()

    async def run(self) -> None:
        """Run to the end. Always finishes with a `run_finished` event."""
        self.recorder.emit("run_started", flow_id=self.flow.id)
        try:
            await self._schedule()
        except Exception as exc:  # a bug in the runner itself
            self.error = _error_info(exc)
            await self._stop("upstream_failed")
        status = "failed" if self.error else "cancelled" if self.cancel_requested.is_set() else "succeeded"
        self.recorder.finish(status=status, outputs=self.outputs, error=self.error, cost_usd=self.cost.total_usd)

    async def _schedule(self) -> None:
        """Start ready nodes and collect finished ones until nothing is left."""
        cancel_waiter = asyncio.create_task(self.cancel_requested.wait())
        try:
            while True:
                if self.cancel_requested.is_set():
                    await self._stop("cancelled")
                    return
                self._start_ready()
                if not self.running:
                    return
                done, _ = await asyncio.wait({*self.running, cancel_waiter}, return_when=asyncio.FIRST_COMPLETED)
                if self.cancel_requested.is_set():
                    continue
                self._collect([task for task in self.running if task in done])
                if self.error:
                    await self._stop("upstream_failed")
                    return
        finally:
            cancel_waiter.cancel()

    def _start_ready(self) -> None:
        """Skip dead nodes and start ready ones. Repeats because a skip can unblock others."""
        changed = True
        while changed:
            changed = False
            for node in list(self.waiting):
                if not self._upstream_settled(node):
                    continue
                inputs = self._inputs_for(node)
                if self._is_dead(node, inputs):
                    self.waiting.remove(node)
                    self.skipped.add(node.id)
                    self.recorder.emit("node_skipped", node_id=node.id, reason="branch_not_taken")
                    changed = True
                elif len(self.running) < self.flow.settings.max_parallel:
                    self.waiting.remove(node)
                    self._start(node, inputs)

    def _upstream_settled(self, node: Node) -> bool:
        return all(e.source in self.values or e.source in self.skipped for e in self.flow.edges if e.target == node.id)

    def _inputs_for(self, node: Node) -> dict[str, Any]:
        """Values arriving on the node's input ports (dead edges bring nothing)."""
        return {
            e.targetHandle: self.values[e.source][e.sourceHandle]
            for e in self.flow.edges
            if e.target == node.id and e.sourceHandle in self.values.get(e.source, {})
        }

    def _is_dead(self, node: Node, inputs: dict[str, Any]) -> bool:
        """True if the node must be skipped because of a branch not taken."""
        has_edges = any(e.target == node.id for e in self.flow.edges)
        if has_edges and not inputs:
            return True
        if node.type == "output":  # runs with whatever arrived
            return False
        return any(port.required and port.name not in inputs for port in node.inputs)

    def _start(self, node: Node, inputs: dict[str, Any]) -> None:
        ctx = RunContext(
            run_id=self.recorder.run_id,
            node_id=node.id,
            settings=self.settings,
            run_inputs=self.run_inputs,
            recorder=self.recorder,
            run_cost=self.cost,
            cancel_requested=self.cancel_requested,
        )
        self.recorder.emit("node_started", node_id=node.id)
        task = asyncio.create_task(self._execute(node, inputs, ctx))
        self.running[task] = (node, ctx)

    async def _execute(self, node: Node, inputs: dict[str, Any], ctx: RunContext) -> tuple[dict[str, Any], int]:
        """Call the node's executor. Returns (outputs, duration in ms)."""
        started = time.monotonic()
        executor = self.executors.get(node.type)
        if executor is None:
            raise NodeError("internal", f"No executor for node type '{node.type}'.")
        outputs = _as_json(await executor(node, inputs, ctx))
        return outputs, int((time.monotonic() - started) * 1000)

    def _collect(self, done: list[asyncio.Task]) -> None:
        """Record the result of each finished node."""
        for task in done:
            node, ctx = self.running.pop(task)
            try:
                outputs, duration_ms = task.result()
            except (Exception, asyncio.CancelledError) as exc:
                error = _error_info(exc)
                ctx.emit("node_failed", error=error)
                self.error = self.error or error
                continue
            self.values[node.id] = outputs
            if node.type == "output":
                self.outputs.update(outputs)
            ctx.emit(
                "node_finished",
                outputs_preview=preview(outputs),
                duration_ms=duration_ms,
                tokens=ctx.tokens,
                cost_usd=ctx.cost_usd,
            )

    async def _stop(self, waiting_reason: str) -> None:
        """Cancel running nodes and mark everything unfinished as skipped."""
        for task in self.running:
            task.cancel()
        await asyncio.gather(*self.running, return_exceptions=True)
        for node, ctx in self.running.values():
            ctx.emit("node_skipped", reason="cancelled")
        for node in self.waiting:
            self.recorder.emit("node_skipped", node_id=node.id, reason=waiting_reason)
        self.running.clear()
        self.waiting.clear()


def _as_json(outputs: Any) -> dict[str, Any]:
    """Executors must return a dict of plain JSON values."""
    if not isinstance(outputs, dict):
        raise NodeError("internal", "The executor did not return a dict of outputs.")
    try:
        return json.loads(json.dumps(outputs, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise NodeError("internal", f"The node's output is not plain JSON: {exc}") from exc


def _error_info(exc: BaseException) -> ErrorInfo:
    if isinstance(exc, NodeError):
        return ErrorInfo(kind=exc.kind, message=exc.message, detail=exc.detail)
    kind = "timeout" if isinstance(exc, TimeoutError) else "internal"
    detail = "".join(traceback.format_exception(exc))
    return ErrorInfo(kind=kind, message=f"{type(exc).__name__}: {exc}", detail=detail)
