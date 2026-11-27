from functools import lru_cache
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Response, status
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.api.errors import add_error_handlers
from app.api.routes import router as invoices_router
from app.config import get_settings
from app.observability.logging import configure_logging
from app.observability.tracing import LangfuseHealthProbe, LangfuseStatus
from app.storage.db import database_is_reachable, get_engine
from app.web.routes import WEB_DIR
from app.web.routes import router as web_router


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unreachable"]
    langfuse: LangfuseStatus


@lru_cache
def get_langfuse_probe() -> LangfuseHealthProbe:
    return LangfuseHealthProbe(get_settings().langfuse_host)


def check_database() -> bool:
    return database_is_reachable(get_engine(get_settings().database_url))


def check_langfuse() -> LangfuseStatus:
    return get_langfuse_probe().status()


def health(
    response: Response,
    database_ok: Annotated[bool, Depends(check_database)],
    langfuse: Annotated[LangfuseStatus, Depends(check_langfuse)],
) -> HealthResponse:
    if not database_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(status="unavailable", database="unreachable", langfuse=langfuse)
    return HealthResponse(status="ok", database="ok", langfuse=langfuse)


def create_app() -> FastAPI:
    app = FastAPI(title="Document Intake Service")
    app.add_api_route("/health", health, methods=["GET"], response_model=HealthResponse)
    app.include_router(invoices_router)
    app.include_router(web_router)
    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
    add_error_handlers(app)
    return app


configure_logging()
app = create_app()
