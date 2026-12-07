"""Saved flows: list, create, read, replace, delete (PLAN.md section 3.7).

Only the *shape* of a flow is checked here: a half-wired flow can be saved.
Graph errors come from POST /flows/validate and block runs, not saving.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from pipelens.runner.engine import parse_flow
from pipelens.runner.errors import FlowRefused

router = APIRouter()


def refused_response(refused: FlowRefused) -> JSONResponse:
    """422 with `{errors: FlowError[]}`."""
    return JSONResponse({"errors": [e.model_dump() for e in refused.errors]}, status_code=422)


def _not_found(flow_id: str) -> HTTPException:
    return HTTPException(404, f"No flow with id '{flow_id}'.")


@router.get("/flows")
def list_flows(request: Request) -> list[dict[str, Any]]:
    return request.app.state.store.list_flows()


@router.post("/flows", status_code=201)
def create_flow(data: dict[str, Any], request: Request):
    try:
        flow = parse_flow(data).model_dump(mode="json")
    except FlowRefused as refused:
        return refused_response(refused)
    if not request.app.state.store.create_flow(flow):
        raise HTTPException(409, f"A flow with id '{flow['id']}' already exists.")
    return flow


@router.get("/flows/{flow_id}")
def get_flow(flow_id: str, request: Request) -> dict[str, Any]:
    flow = request.app.state.store.get_flow(flow_id)
    if flow is None:
        raise _not_found(flow_id)
    return flow


@router.put("/flows/{flow_id}")
def replace_flow(flow_id: str, data: dict[str, Any], request: Request):
    try:
        flow = parse_flow(data).model_dump(mode="json")
    except FlowRefused as refused:
        return refused_response(refused)
    if flow["id"] != flow_id:
        raise HTTPException(422, "The flow's id does not match the id in the URL.")
    if not request.app.state.store.update_flow(flow):
        raise _not_found(flow_id)
    return flow


@router.delete("/flows/{flow_id}", status_code=204)
def delete_flow(flow_id: str, request: Request) -> Response:
    if not request.app.state.store.delete_flow(flow_id):
        raise _not_found(flow_id)
    return Response(status_code=204)
