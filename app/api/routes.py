from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.auth import require_bearer
from app.api.errors import error_response, not_found
from app.api.schemas import (
    ErrorResponse,
    InvoiceListResponse,
    InvoiceRequest,
    InvoiceResponse,
    failure_body,
    invoice_response,
    summary_out,
)
from app.config import Settings, get_settings
from app.dependencies import get_pipeline_deps, get_session
from app.domain.models import InvoiceStatus, Source
from app.pipeline import PipelineDeps, process_invoice
from app.storage.repository import get_invoice, list_invoices

router = APIRouter(prefix="/api/invoices", dependencies=[Depends(require_bearer)])

FAILED_RESPONSES: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    502: {"model": ErrorResponse},
}


@router.post("", response_model=InvoiceResponse, responses=FAILED_RESPONSES)
def post_invoice(
    request: InvoiceRequest,
    deps: Annotated[PipelineDeps, Depends(get_pipeline_deps)],
) -> InvoiceResponse | JSONResponse:
    processed = process_invoice(
        request.text, source=Source.API, source_name=request.source_name, deps=deps
    )
    if processed.status is InvoiceStatus.FAILED:
        body = failure_body(processed)
        return error_response(502, body.code, body.message, body.details, body.invoice_id)
    return invoice_response(processed, deps.settings)


@router.get("", response_model=InvoiceListResponse)
def get_invoices(
    session: Annotated[Session, Depends(get_session)],
    status: InvoiceStatus | None = None,
    source: Source | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InvoiceListResponse:
    summaries = list_invoices(
        session, status=status, source=source, include_eval=True, limit=limit, offset=offset
    )
    return InvoiceListResponse(
        items=[summary_out(summary) for summary in summaries], limit=limit, offset=offset
    )


@router.get(
    "/{invoice_id}", response_model=InvoiceResponse, responses={404: {"model": ErrorResponse}}
)
def get_invoice_by_id(
    invoice_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InvoiceResponse:
    processed = get_invoice(session, invoice_id)
    if processed is None:
        raise not_found()
    return invoice_response(processed, settings)
