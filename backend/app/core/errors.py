from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        fields: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields
        self.headers = headers
        self.data = data


def error_payload(
    code: str,
    message: str,
    *,
    fields: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if fields:
        error["fields"] = fields
    if data:
        error["data"] = data
    return {"error": error}


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    fields: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    data: dict[str, Any] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_payload(code, message, fields=fields, data=data),
        headers=headers,
    )


async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    return error_response(
        exc.status_code,
        exc.code,
        exc.message,
        fields=exc.fields,
        headers=exc.headers,
        data=exc.data,
    )


async def http_exception_handler(
    _request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    status_code = exc.status_code
    if status_code == 404:
        code, message = "not_found", "Not found"
    elif status_code == 405:
        code, message = "method_not_allowed", "Method not allowed"
    else:
        code = f"http_{status_code}"
        message = str(exc.detail) if exc.detail else "Request failed"
    return error_response(
        status_code,
        code,
        message,
        headers=dict(exc.headers) if exc.headers else None,
    )


async def validation_exception_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    fields: dict[str, str] = {}
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", []) if part != "body"]
        key = ".".join(loc) or "request"
        fields[key] = str(err.get("msg", "Invalid value"))
    return error_response(
        422,
        "validation_error",
        "Invalid request",
        fields=fields,
    )
