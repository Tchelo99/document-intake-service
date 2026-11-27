from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from app.config import Settings
from app.domain.models import InvoiceStatus, NormalisedInvoice, ProcessedInvoice, Source
from app.observability.tracing import trace_url
from app.storage.repository import InvoiceSummary

Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]
Quantity = Annotated[
    Decimal, PlainSerializer(lambda v: format(v.normalize(), "f"), return_type=str)
]


class InvoiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    source_name: str | None = Field(default=None, max_length=255)


class LineItemOut(BaseModel):
    description: str
    quantity: Quantity | None
    unit_price: Money | None
    amount: Money | None


class InvoiceOut(BaseModel):
    supplier_name: str | None
    invoice_number: str | None
    invoice_date: date | None
    invoice_date_raw: str | None
    currency: str | None
    currency_raw: str | None
    total: Money | None
    tax_amount: Money | None
    line_items: list[LineItemOut]


class IssueOut(BaseModel):
    code: str
    field: str | None
    message: str


class CheckOut(BaseModel):
    rule: str
    passed: bool | None


class TokensOut(BaseModel):
    input_cache_hit: int
    input_cache_miss: int
    output: int


class MetaOut(BaseModel):
    source: Source
    source_name: str | None
    created_at: datetime
    model: str
    prompt_version: str
    attempts: int
    tokens: TokensOut
    cost_usd: str
    latency_ms: int
    trace_id: str | None
    trace_url: str | None


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, str | int] | None
    invoice_id: UUID | None


class InvoiceResponse(BaseModel):
    id: UUID
    status: InvoiceStatus
    rejection_reasons: list[IssueOut]
    warnings: list[IssueOut]
    invoice: InvoiceOut | None
    checks: list[CheckOut]
    meta: MetaOut
    error: ErrorBody | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class InvoiceSummaryOut(BaseModel):
    id: UUID
    created_at: datetime
    status: InvoiceStatus
    supplier_name: str | None
    invoice_number: str | None
    total: Money | None
    currency: str | None
    invoice_date: date | None
    source: Source


class InvoiceListResponse(BaseModel):
    items: list[InvoiceSummaryOut]
    limit: int
    offset: int


def failure_body(processed: ProcessedInvoice) -> ErrorBody:
    return ErrorBody(
        code=processed.error_code or "internal_error",
        message=processed.error_message or "",
        details=processed.error_details,
        invoice_id=processed.id,
    )


def invoice_response(processed: ProcessedInvoice, settings: Settings) -> InvoiceResponse:
    failed = processed.status is InvoiceStatus.FAILED
    return InvoiceResponse(
        id=processed.id,
        status=processed.status,
        rejection_reasons=[
            IssueOut.model_validate(issue.model_dump()) for issue in processed.rejection_reasons
        ],
        warnings=[IssueOut.model_validate(issue.model_dump()) for issue in processed.warnings],
        invoice=None if processed.invoice is None else _invoice_out(processed.invoice),
        checks=[CheckOut.model_validate(check.model_dump()) for check in processed.checks],
        meta=MetaOut(
            source=processed.source,
            source_name=processed.source_name,
            created_at=processed.created_at,
            model=processed.model,
            prompt_version=processed.prompt_version,
            attempts=processed.attempts,
            tokens=TokensOut.model_validate(processed.tokens.model_dump()),
            cost_usd=f"{processed.cost_usd:.6f}",
            latency_ms=processed.latency_ms,
            trace_id=processed.trace_id,
            trace_url=trace_url(settings, processed.trace_id),
        ),
        error=failure_body(processed) if failed else None,
    )


def summary_out(summary: InvoiceSummary) -> InvoiceSummaryOut:
    return InvoiceSummaryOut.model_validate(summary.model_dump())


def _invoice_out(invoice: NormalisedInvoice) -> InvoiceOut:
    return InvoiceOut(
        supplier_name=invoice.supplier_name,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        invoice_date_raw=invoice.invoice_date_raw,
        currency=invoice.currency,
        currency_raw=invoice.currency_raw,
        total=invoice.total,
        tax_amount=invoice.tax_amount,
        line_items=[LineItemOut.model_validate(line.model_dump()) for line in invoice.line_items],
    )
