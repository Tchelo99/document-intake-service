"""Static bearer-token authentication for the API and the LLM-calling UI endpoint.

Public deployment (PRD D-017): when `API_BEARER_TOKEN` is set, routes using
`require_bearer` as a dependency require an `Authorization: Bearer <token>` header.
An empty token disables the check — kept so local `make up` and the integration
tests run as before. The comparison uses `hmac.compare_digest` so the server
never leaks token-length timing.
"""

import hmac
from typing import Annotated

from fastapi import Depends, Header

from app.api.errors import ApiError
from app.config import Settings, get_settings


def _unauthorized(message: str) -> ApiError:
    error = ApiError(401, "unauthorized", message)
    error.headers = {"WWW-Authenticate": 'Bearer realm="document-intake-service"'}
    return error


def require_bearer(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    expected = settings.api_bearer_token.get_secret_value()
    if not expected:
        return
    if not authorization or not authorization.startswith("Bearer "):
        raise _unauthorized("Missing or malformed bearer token.")
    presented = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(presented.encode("utf-8"), expected.encode("utf-8")):
        raise _unauthorized("Invalid bearer token.")
