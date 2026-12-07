"""Numbers a run's events, saves them, then pushes them to live listeners."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from pipelens.runner.events import RunEventMessage
from pipelens.store.db import Store


class RunRecorder:
    """Used only from the event loop thread, so no locking is needed."""

    def __init__(self, run_id: str, store: Store) -> None:
        self.run_id = run_id
        self.store = store
        self.finished = False
        self._seq = 0
        self._listeners: set[asyncio.Queue] = set()

    def emit(self, event_type: str, **fields: Any) -> None:
        event = self._build(event_type, fields)
        self.store.add_event(event)
        self._publish(event)

    def finish(self, **fields: Any) -> None:
        """Emit `run_finished` and store the run's final status."""
        event = self._build("run_finished", fields)
        self.store.finish_run(event)
        self.finished = True
        self._publish(event)

    def subscribe(self) -> asyncio.Queue | None:
        """A queue that receives every new event, or None if the run is over."""
        if self.finished:
            return None
        queue: asyncio.Queue = asyncio.Queue()
        self._listeners.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._listeners.discard(queue)

    def _build(self, event_type: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Check the event against the event models and give it the next seq."""
        data = {"run_id": self.run_id, "seq": self._seq + 1, "ts": time.time(), "type": event_type, **fields}
        event = RunEventMessage.model_validate(data).model_dump(mode="json")
        self._seq += 1
        return event

    def _publish(self, event: dict[str, Any]) -> None:
        for queue in self._listeners:
            queue.put_nowait(event)
