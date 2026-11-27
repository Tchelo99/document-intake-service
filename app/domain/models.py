from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class InvoiceStatus(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    FAILED = "failed"


class Source(StrEnum):
    API = "api"
    UI = "ui"
    EVAL = "eval"


class ReasonCode(StrEnum):
    MISSING_FIELD = "missing_field"
    INVOICE_DATE_INVALID = "invoice_date_invalid"
    TOTALS_MISMATCH = "totals_mismatch"


class WarningCode(StrEnum):
    LINE_ARITHMETIC = "line_arithmetic"
    TAX_MISSING = "tax_missing"
    PRECISION_LOST = "precision_lost"


class DateStatus(StrEnum):
    OK = "ok"
    MISSING = "missing"
    """Nothing was written."""
    INVALID = "invalid"
    """Something was written, but it is not a real or parseable date."""


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class Issue(FrozenModel):
    """A rejection reason or a warning."""

    code: str
    field: str | None
    message: str


class Check(FrozenModel):
    rule: str
    passed: bool | None
    """None when the rule was skipped."""


class RawLineItem(FrozenModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    description: str
    quantity: Decimal | None
    unit_price: Decimal | None
    amount: Decimal | None


class RawExtraction(FrozenModel):
    """Exactly what the LLM must return: values as written, no arithmetic."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    supplier_name: str | None
    invoice_number: str | None
    date_raw: str | None
    currency_raw: str | None
    total: Decimal | None
    tax_amount: Decimal | None
    line_items: list[RawLineItem]


class LineItem(FrozenModel):
    description: str
    quantity: Decimal | None
    """As written, not quantised."""
    unit_price: Decimal | None
    amount: Decimal | None


class NormalisedInvoice(FrozenModel):
    supplier_name: str | None
    invoice_number: str | None
    invoice_date: date | None
    invoice_date_raw: str | None
    date_status: DateStatus
    currency: str | None
    """ISO 4217 code."""
    currency_raw: str | None
    total: Decimal | None
    tax_amount: Decimal | None
    line_items: list[LineItem]


class ValidationOutcome(FrozenModel):
    status: InvoiceStatus
    """ACCEPTED or REJECTED only."""
    rejection_reasons: list[Issue]
    warnings: list[Issue]
    checks: list[Check]


class TokenUsage(FrozenModel):
    input_cache_hit: int
    input_cache_miss: int
    output: int


class ProcessedInvoice(FrozenModel):
    """Returned by process_invoice() for every outcome."""

    id: UUID
    created_at: datetime
    source: Source
    source_name: str | None
    status: InvoiceStatus
    invoice: NormalisedInvoice | None
    """None only when FAILED."""
    rejection_reasons: list[Issue]
    warnings: list[Issue]
    checks: list[Check]
    error_code: str | None
    """"extraction_failed" or "llm_unavailable" when FAILED."""
    error_message: str | None
    error_details: dict[str, str | int] | None
    model: str
    model_returned: str | None
    prompt_version: str
    attempts: int
    tokens: TokenUsage
    cost_usd: Decimal
    latency_ms: int
    llm_latency_ms: int
    trace_id: str | None


class FailureCode(StrEnum):
    EXTRACTION_FAILED = "extraction_failed"
    LLM_UNAVAILABLE = "llm_unavailable"


FAILURE_MESSAGES = {
    FailureCode.EXTRACTION_FAILED: (
        "The LLM output did not match the extraction schema after 1 repair retry."
    ),
    FailureCode.LLM_UNAVAILABLE: "The LLM API could not be reached.",
}


def failure_details(code: FailureCode, attempts: int, error: str) -> dict[str, str | int]:
    """Details of a FAILED record (PRD §4.10.9), rebuilt the same way when read back."""
    if code is FailureCode.EXTRACTION_FAILED:
        return {"attempts": attempts, "last_error": error}
    return {"reason": error}
