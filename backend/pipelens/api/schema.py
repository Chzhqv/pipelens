"""Schema + validation endpoints (M1). Flow CRUD comes in M2."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ValidationError

from pipelens.flow.migrate import MigrationError, load_flow
from pipelens.flow.schema import Flow
from pipelens.flow.validate import FlowError, validate_flow

router = APIRouter()


@router.get("/schema/flow")
def flow_schema() -> dict:
    return Flow.model_json_schema()


class ValidateResult(BaseModel):
    ok: bool
    errors: list[FlowError]


@router.post("/flows/validate")
def validate(data: dict[str, Any]) -> ValidateResult:
    """Check a flow. Always 200: problems are in `errors` so the canvas can show them all."""
    try:
        flow = load_flow(data)
    except MigrationError as exc:
        return ValidateResult(ok=False, errors=[FlowError(code="bad_settings", message=str(exc))])
    except ValidationError as exc:
        return ValidateResult(
            ok=False,
            errors=[
                FlowError(code="bad_settings", message=f"{'.'.join(map(str, e['loc']))}: {e['msg']}")
                for e in exc.errors()
            ],
        )
    errors = validate_flow(flow)
    return ValidateResult(ok=not errors, errors=errors)
