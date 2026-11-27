from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models import (
    FAILURE_MESSAGES,
    Check,
    DateStatus,
    FailureCode,
    FrozenModel,
    InvoiceStatus,
    Issue,
    LineItem,
    NormalisedInvoice,
    ProcessedInvoice,
    Source,
    TokenUsage,
    failure_details,
)
from app.extraction.client import LLMCall
from app.intake.text import text_sha256
from app.storage.tables import InvoiceRow, LineItemRow


class InvoiceSummary(FrozenModel):
    id: UUID
    created_at: datetime
    status: InvoiceStatus
    supplier_name: str | None
    invoice_number: str | None
    total: Decimal | None
    currency: str | None
    invoice_date: date | None
    source: Source


def invoice_to_row(
    processed: ProcessedInvoice,
    raw_text: str,
    raw_llm_outputs: list[LLMCall],
    eval_run_id: UUID | None,
) -> InvoiceRow:
    invoice = processed.invoice
    row = InvoiceRow(
        id=processed.id,
        created_at=processed.created_at,
        source=processed.source.value,
        source_name=processed.source_name,
        eval_run_id=eval_run_id,
        raw_text=raw_text,
        text_sha256=text_sha256(raw_text),
        status=processed.status.value,
        rejection_reasons=[issue.model_dump(mode="json") for issue in processed.rejection_reasons],
        warnings=[issue.model_dump(mode="json") for issue in processed.warnings],
        checks=[check.model_dump(mode="json") for check in processed.checks],
        raw_llm_outputs=[_call_json(call) for call in raw_llm_outputs],
        error_code=processed.error_code,
        extraction_error=_extraction_error(processed),
        prompt_version=processed.prompt_version,
        model=processed.model,
        model_returned=processed.model_returned,
        attempts=processed.attempts,
        input_cache_hit_tokens=processed.tokens.input_cache_hit,
        input_cache_miss_tokens=processed.tokens.input_cache_miss,
        output_tokens=processed.tokens.output,
        cost_usd=processed.cost_usd,
        latency_ms=processed.latency_ms,
        llm_latency_ms=processed.llm_latency_ms,
        langfuse_trace_id=processed.trace_id,
    )
    if invoice is not None:
        row.supplier_name = invoice.supplier_name
        row.invoice_number = invoice.invoice_number
        row.invoice_date = invoice.invoice_date
        row.invoice_date_raw = invoice.invoice_date_raw
        row.currency = invoice.currency
        row.currency_raw = invoice.currency_raw
        row.total = invoice.total
        row.tax_amount = invoice.tax_amount
        row.line_items = [
            LineItemRow(
                position=position,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                amount=line.amount,
            )
            for position, line in enumerate(invoice.line_items)
        ]
    return row


def row_to_processed(row: InvoiceRow) -> ProcessedInvoice:
    status = InvoiceStatus(row.status)
    error_message = None
    error_details = None
    if row.error_code is not None:
        code = FailureCode(row.error_code)
        error_message = FAILURE_MESSAGES[code]
        error_details = failure_details(code, row.attempts, row.extraction_error or "")
    return ProcessedInvoice(
        id=row.id,
        created_at=row.created_at,
        source=Source(row.source),
        source_name=row.source_name,
        status=status,
        invoice=None if status is InvoiceStatus.FAILED else _invoice_from_row(row),
        rejection_reasons=[Issue.model_validate(item) for item in row.rejection_reasons],
        warnings=[Issue.model_validate(item) for item in row.warnings],
        checks=[Check.model_validate(item) for item in row.checks],
        error_code=row.error_code,
        error_message=error_message,
        error_details=error_details,
        model=row.model,
        model_returned=row.model_returned,
        prompt_version=row.prompt_version,
        attempts=row.attempts,
        tokens=TokenUsage(
            input_cache_hit=row.input_cache_hit_tokens,
            input_cache_miss=row.input_cache_miss_tokens,
            output=row.output_tokens,
        ),
        cost_usd=row.cost_usd,
        latency_ms=row.latency_ms,
        llm_latency_ms=row.llm_latency_ms,
        trace_id=row.langfuse_trace_id,
    )


def save_invoice(
    session: Session,
    processed: ProcessedInvoice,
    raw_text: str,
    raw_llm_outputs: list[LLMCall],
    eval_run_id: UUID | None,
) -> None:
    session.add(invoice_to_row(processed, raw_text, raw_llm_outputs, eval_run_id))
    session.flush()


def get_invoice(session: Session, invoice_id: UUID) -> ProcessedInvoice | None:
    row = session.get(InvoiceRow, invoice_id)
    return None if row is None else row_to_processed(row)


def get_raw_text(session: Session, invoice_id: UUID) -> str | None:
    return session.scalar(select(InvoiceRow.raw_text).where(InvoiceRow.id == invoice_id))


def list_invoices(
    session: Session,
    *,
    status: InvoiceStatus | None,
    source: Source | None,
    include_eval: bool,
    limit: int,
    offset: int,
) -> list[InvoiceSummary]:
    query = select(InvoiceRow).order_by(InvoiceRow.created_at.desc(), InvoiceRow.id)
    if status is not None:
        query = query.where(InvoiceRow.status == status.value)
    if source is not None:
        query = query.where(InvoiceRow.source == source.value)
    if not include_eval:
        query = query.where(InvoiceRow.source != Source.EVAL.value)
    rows = session.scalars(query.limit(limit).offset(offset))
    return [
        InvoiceSummary(
            id=row.id,
            created_at=row.created_at,
            status=InvoiceStatus(row.status),
            supplier_name=row.supplier_name,
            invoice_number=row.invoice_number,
            total=row.total,
            currency=row.currency,
            invoice_date=row.invoice_date,
            source=Source(row.source),
        )
        for row in rows
    ]


def _invoice_from_row(row: InvoiceRow) -> NormalisedInvoice:
    return NormalisedInvoice(
        supplier_name=row.supplier_name,
        invoice_number=row.invoice_number,
        invoice_date=row.invoice_date,
        invoice_date_raw=row.invoice_date_raw,
        date_status=_date_status(row.invoice_date, row.invoice_date_raw),
        currency=row.currency,
        currency_raw=row.currency_raw,
        total=row.total,
        tax_amount=row.tax_amount,
        line_items=[
            LineItem(
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                amount=line.amount,
            )
            for line in row.line_items
        ],
    )


def _date_status(invoice_date: date | None, invoice_date_raw: str | None) -> DateStatus:
    if invoice_date is not None:
        return DateStatus.OK
    return DateStatus.MISSING if invoice_date_raw is None else DateStatus.INVALID


def _extraction_error(processed: ProcessedInvoice) -> str | None:
    details = processed.error_details or {}
    error = details.get("last_error", details.get("reason"))
    return None if error is None else str(error)


def _call_json(call: LLMCall) -> dict[str, object]:
    return {
        "content": call.content,
        "usage": call.usage.model_dump(),
        "model_returned": call.model_returned,
        "latency_ms": call.latency_ms,
    }
