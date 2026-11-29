from typing import Annotated, NoReturn

from fastapi import APIRouter, Header, Request
from fastapi.responses import Response

from app.api.errors import PROBLEM_RESPONSES, APIError

router = APIRouter(responses=PROBLEM_RESPONSES)


def _later() -> NoReturn:
    raise APIError(501, "INTERNAL", "Not implemented yet")


Idempotency = Annotated[str, Header(alias="Idempotency-Key")]
Match = Annotated[str, Header(alias="If-Match")]


@router.post("/v1/dev/fault", status_code=204)
def arm_fault(body: dict[str, str], request: Request) -> Response:
    """Arm a one-shot commit fault for the next turn. Only answers in dev."""
    from app.config import get_settings

    if get_settings().env != "dev":
        raise APIError(404, "INTERNAL", "Not found")
    stage = body.get("stage")
    if stage not in {"after_score", "before_commit", "mid_commit"}:
        raise APIError(422, "VALIDATION_ERROR", "Unknown fault stage")
    request.app.state.fault = {"stage": stage}
    return Response(status_code=204)
