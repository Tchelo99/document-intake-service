import logging
from uuid import UUID

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.schemas import ErrorBody, ErrorResponse
from app.intake.text import InvalidInput

logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers: dict[str, str] | None = None


def not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found", "Invoice not found.")


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, str | int] | None = None,
    invoice_id: UUID | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, details=details, invoice_id=invoice_id)
    )
    return JSONResponse(
        status_code=status_code, content=body.model_dump(mode="json"), headers=headers
    )


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def request_validation(request: Request, error: RequestValidationError) -> JSONResponse:
        details: dict[str, str | int] | None = None
        errors = error.errors()
        if errors:
            first = errors[0]
            location = [str(part) for part in first["loc"]]
            details = {"field": ".".join(location[1:]) or location[0], "reason": str(first["msg"])}
        return error_response(422, "invalid_input", "Request body is invalid.", details)

    @app.exception_handler(InvalidInput)
    async def invalid_input(request: Request, error: InvalidInput) -> JSONResponse:
        return error_response(422, "invalid_input", str(error))

    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError) -> JSONResponse:
        return error_response(error.status_code, error.code, error.message, headers=error.headers)

    @app.exception_handler(Exception)
    async def internal_error(request: Request, error: Exception) -> JSONResponse:
        logger.exception(
            "request_failed", extra={"path": request.url.path, "error_code": "internal_error"}
        )
        return error_response(500, "internal_error", "Internal error.")
