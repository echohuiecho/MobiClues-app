from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm.exc import StaleDataError

from app.api.schemas import Problem
from app.observability import request_id_var

PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    "401": {"model": Problem, "description": "Sign in again"},
    "403": {"model": Problem, "description": "Not allowed"},
    "404": {"model": Problem, "description": "Not found"},
    "409": {"model": Problem, "description": "Conflict"},
    "422": {"model": Problem, "description": "Problem details"},
}


class APIError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str | None = None,
        *,
        retryable: bool = False,
        session_id: str | None = None,
    ) -> None:
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.retryable = retryable
        self.session_id = session_id
        super().__init__(title)


def problem_response(problem: Problem, status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=problem.model_dump(exclude_none=True),
        media_type="application/problem+json",
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(APIError)
    async def on_api_error(_request: Request, exc: APIError) -> JSONResponse:
        return problem_response(
            Problem(
                type=f"https://mobiclues.app/errors/{exc.code}",
                title=exc.title,
                status=exc.status,
                code=exc.code,
                detail=exc.detail,
                retryable=exc.retryable,
                request_id=request_id_var.get() or None,
                session_id=exc.session_id,
            ),
            exc.status,
        )

    @app.exception_handler(StaleDataError)
    @app.exception_handler(DBAPIError)
    async def on_stale(request: Request, exc: Exception) -> JSONResponse:
        """A version-guarded write lost a race: another request changed the row first."""
        stale = isinstance(exc, StaleDataError) or (
            isinstance(exc, DBAPIError) and getattr(exc.orig, "code", None) == "MC409"
        )
        if not stale:
            raise exc
        trade = "trades" in str(exc)
        return await on_api_error(
            request,
            APIError(409, "TRADE_STALE", "That offer changed")
            if trade
            else APIError(409, "VERSION_CONFLICT", "The expedition moved on"),
        )

    @app.exception_handler(RequestValidationError)
    async def on_validation(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return problem_response(
            Problem(
                type="https://mobiclues.app/errors/VALIDATION_ERROR",
                title="The request could not be read",
                status=422,
                code="VALIDATION_ERROR",
                detail="Check the fields and try again.",
                retryable=False,
                request_id=request_id_var.get() or None,
            ),
            422,
        )
