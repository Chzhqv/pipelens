"""Live run events over a WebSocket, with replay (PLAN.md section 3.3).

`?after_seq=N` first sends the saved events after N, then the new ones.
The server closes the socket after `run_finished`.
"""

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()

NO_SUCH_RUN = 4404


@router.websocket("/runs/{run_id}/events")
async def run_events(websocket: WebSocket, run_id: str, after_seq: int = 0) -> None:
    store, runs = websocket.app.state.store, websocket.app.state.runs
    await websocket.accept()
    if store.get_run(run_id) is None:
        await websocket.close(code=NO_SUCH_RUN, reason="No such run.")
        return
    # Subscribe before reading the saved events, so none can fall in between.
    queue = runs.subscribe(run_id)
    sender = asyncio.create_task(_send_events(websocket, store.get_events(run_id, after_seq), after_seq, queue))
    # Also watch for the browser leaving: a quiet node may send nothing for minutes.
    watcher = asyncio.create_task(_wait_for_disconnect(websocket))
    try:
        await asyncio.wait({sender, watcher}, return_when=asyncio.FIRST_COMPLETED)
        if sender.done():
            sender.result()  # raise what went wrong while sending, if anything
            await websocket.close()
    except WebSocketDisconnect:
        pass  # the browser went away; it can reconnect with after_seq
    finally:
        sender.cancel()
        watcher.cancel()
        if queue is not None:
            runs.unsubscribe(run_id, queue)


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    """Return when the client closes. Anything it sends is ignored."""
    while (await websocket.receive())["type"] != "websocket.disconnect":
        pass


async def _send_events(websocket: WebSocket, saved: list[dict], last_seq: int, queue: asyncio.Queue | None) -> None:
    """Send saved events, then live ones, until `run_finished`."""
    for event in saved:
        await websocket.send_json(event)
        last_seq = event["seq"]
        if event["type"] == "run_finished":
            return
    while queue is not None:
        event = await queue.get()
        if event["seq"] <= last_seq:
            continue  # already sent from the saved events
        await websocket.send_json(event)
        if event["type"] == "run_finished":
            return
