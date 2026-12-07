"""Start, read and cancel runs (PLAN.md section 3.7)."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from pipelens.api.flows import refused_response
from pipelens.runner.engine import parse_flow
from pipelens.runner.errors import FlowRefused

router = APIRouter()


class RunRequest(BaseModel):
    """`{flow_id?, flow?, inputs}` with exactly one of flow_id and flow.

    A bare flow file as the whole body also works (handy with curl).
    """

    model_config = ConfigDict(extra="forbid")

    flow_id: str | None = None
    flow: dict[str, Any] | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def wrap_bare_flow(cls, data: Any) -> Any:
        if isinstance(data, dict) and "nodes" in data:
            return {"flow": data}
        return data

    @model_validator(mode="after")
    def exactly_one_flow(self) -> "RunRequest":
        if (self.flow_id is None) == (self.flow is None):
            raise ValueError("Send exactly one of 'flow_id' and 'flow'.")
        return self


@router.post("/runs", status_code=201)
async def create_run(body: RunRequest, request: Request):
    data = body.flow
    if body.flow_id is not None:
        data = request.app.state.store.get_flow(body.flow_id)
        if data is None:
            raise HTTPException(404, f"No flow with id '{body.flow_id}'.")
    try:
        run_id = request.app.state.runs.start(parse_flow(data), body.inputs)
    except FlowRefused as refused:
        return refused_response(refused)
    return {"run_id": run_id}


@router.get("/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    store = request.app.state.store
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(404, f"No run with id '{run_id}'.")
    return {**run, "events": store.get_events(run_id)}


@router.post("/runs/{run_id}/cancel", status_code=202)
async def cancel_run(run_id: str, request: Request) -> dict[str, str]:
    if request.app.state.store.get_run(run_id) is None:
        raise HTTPException(404, f"No run with id '{run_id}'.")
    request.app.state.runs.cancel(run_id)
    return {"run_id": run_id}
