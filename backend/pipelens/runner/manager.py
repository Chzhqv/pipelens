"""Keeps track of the runs that are happening right now."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any

from pipelens.config import Settings
from pipelens.flow.schema import Flow
from pipelens.runner.engine import FlowRun, check_runnable
from pipelens.runner.executors import EXECUTORS, Executor
from pipelens.runner.recorder import RunRecorder
from pipelens.store.db import Store


@dataclass
class ActiveRun:
    flow_run: FlowRun
    task: asyncio.Task


class RunManager:
    def __init__(self, store: Store, settings: Settings) -> None:
        self.store = store
        self.settings = settings
        self.executors: dict[str, Executor] = dict(EXECUTORS)  # tests swap in stubs
        self.active: dict[str, ActiveRun] = {}

    def start(self, flow: Flow, run_inputs: dict[str, Any]) -> str:
        """Check the flow, save a snapshot and start it. Raises FlowRefused.

        Must be called from the event loop (an `async def` route).
        """
        check_runnable(flow, run_inputs)
        run_id = f"run_{uuid.uuid4().hex[:16]}"
        self.store.create_run(run_id, flow.model_dump(mode="json"), run_inputs)
        recorder = RunRecorder(run_id, self.store)
        flow_run = FlowRun(flow, run_inputs, self.settings, recorder, self.executors)
        task = asyncio.create_task(flow_run.run())
        self.active[run_id] = ActiveRun(flow_run, task)
        task.add_done_callback(lambda _: self.active.pop(run_id, None))
        return run_id

    def cancel(self, run_id: str) -> None:
        """Ask a run to stop. Does nothing if it already ended."""
        if run := self.active.get(run_id):
            run.flow_run.cancel()

    def subscribe(self, run_id: str) -> asyncio.Queue | None:
        """Live events of a run, or None if it is not running."""
        run = self.active.get(run_id)
        return run.flow_run.recorder.subscribe() if run else None

    def unsubscribe(self, run_id: str, queue: asyncio.Queue) -> None:
        if run := self.active.get(run_id):
            run.flow_run.recorder.unsubscribe(queue)

    async def shutdown(self) -> None:
        """Cancel every run and wait until they have stopped."""
        runs = list(self.active.values())
        for run in runs:
            run.flow_run.cancel()
        await asyncio.gather(*(run.task for run in runs), return_exceptions=True)
