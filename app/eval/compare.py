from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

from app.domain.models import (
    InvoiceStatus,
    Issue,
    LineItem,
    NormalisedInvoice,
    ProcessedInvoice,
    RawExtraction,
    RawLineItem,
    ReasonCode,
)
from app.eval.samples import ExpectedInvoice, ExpectedLineItem, Sample

CENT = Decimal("0.01")
MICRO_USD = Decimal("0.000001")

SCORED_FIELDS: tuple[str, ...] = (
    "supplier_name",
    "invoice_number",
    "invoice_date",
    "currency",
    "total",
    "tax_amount",
    "line_items",
    "status",
)
EXPECTED_CAUSES: dict[str, frozenset[str]] = {
    "Line items plus tax do not add up to the stated total.": frozenset({"totals_mismatch"}),
    "Invoice date is not a valid date.": frozenset({"invoice_date_invalid"}),
    "Required field missing: invoice number.": frozenset({"missing_field:invoice_number"}),
}

Stage = Literal["extraction", "code", "unknown"]


@dataclass(frozen=True)
class ActualInvoice:
    status: InvoiceStatus
    invoice: NormalisedInvoice | None
    """None when FAILED."""
    reason_keys: frozenset[str]


@dataclass(frozen=True)
class FieldMiss:
    field: str
    expected: str
    actual: str
    stage: Stage


@dataclass(frozen=True)
class ItemComparison:
    file: str
    field_scores: dict[str, bool]
    exact_match: bool
    cause_match: bool | None
    """None when the invoice is expected accepted."""
    false_accept: bool
    false_reject: bool
    extraction_failed: bool
    misses: list[FieldMiss]


@dataclass(frozen=True)
class ItemRun:
    comparison: ItemComparison
    invoice_id: UUID | None
    cost_usd: Decimal
    latency_ms: int
    attempts: int
    schema_failures: int


@dataclass(frozen=True)
class RunSummary:
    items: int
    field_correct: dict[str, int]
    exact_matches: int
    false_accepts: int
    false_rejects: int
    cause_matches: int
    cause_total: int
    cost_total_usd: Decimal
    cost_mean_usd: Decimal
    latency_p50_ms: int
    latency_max_ms: int
    schema_failures: int
    repair_retries: int
    extraction_failures: int


def same_number(a: Decimal | None, b: Decimal | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return a.quantize(CENT, rounding=ROUND_HALF_UP) == b.quantize(CENT, rounding=ROUND_HALF_UP)


def same_text(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return " ".join(a.split()) == " ".join(b.split())


def same_date(a: date | None, b: date | None) -> bool:
    return a == b


def same_line_items(expected: Sequence[ExpectedLineItem], actual: Sequence[LineItem]) -> bool:
    return len(expected) == len(actual) and all(
        same_text(e.description, a.description)
        and same_number(e.quantity, a.quantity)
        and same_number(e.unit_price, a.unit_price)
        and same_number(e.amount, a.amount)
        for e, a in zip(expected, actual, strict=True)
    )


def reason_key(issue: Issue) -> str:
    if issue.code == ReasonCode.MISSING_FIELD:
        return f"missing_field:{issue.field}"
    return issue.code


def actual_from_processed(processed: ProcessedInvoice) -> ActualInvoice:
    return ActualInvoice(
        status=processed.status,
        invoice=processed.invoice,
        reason_keys=frozenset(reason_key(issue) for issue in processed.rejection_reasons),
    )


def compare_item(
    sample: Sample,
    actual: ActualInvoice,
    raw: RawExtraction | None,
    as_written: RawExtraction | None,
) -> ItemComparison:
    """Score one invoice against expected.json and attribute each miss to a stage."""
    expected = sample.expected
    failed = actual.status == InvoiceStatus.FAILED or actual.invoice is None
    if actual.invoice is None or failed:
        field_scores = dict.fromkeys(SCORED_FIELDS, False)
    else:
        field_scores = _field_scores(expected, actual.invoice, actual.status)

    expected_rejected = expected.status == InvoiceStatus.REJECTED
    cause_match: bool | None = None
    if expected_rejected:
        expected_keys = EXPECTED_CAUSES[expected.rejection_reason or ""]
        cause_match = not failed and actual.reason_keys == expected_keys

    misses = [
        FieldMiss(
            field=name,
            expected=_expected_text(expected, name),
            actual=_actual_text(actual, name),
            stage=_stage(name, raw, as_written),
        )
        for name in SCORED_FIELDS
        if not field_scores[name]
    ]
    return ItemComparison(
        file=sample.file,
        field_scores=field_scores,
        exact_match=all(field_scores.values()),
        cause_match=cause_match,
        false_accept=expected_rejected and actual.status == InvoiceStatus.ACCEPTED,
        false_reject=expected.status == InvoiceStatus.ACCEPTED
        and actual.status == InvoiceStatus.REJECTED,
        extraction_failed=failed,
        misses=misses,
    )


def _field_scores(
    expected: ExpectedInvoice, invoice: NormalisedInvoice, status: InvoiceStatus
) -> dict[str, bool]:
    return {
        "supplier_name": same_text(expected.supplier_name, invoice.supplier_name),
        "invoice_number": same_text(expected.invoice_number, invoice.invoice_number),
        "invoice_date": same_date(expected.invoice_date, invoice.invoice_date),
        "currency": same_text(expected.currency, invoice.currency),
        "total": same_number(expected.total, invoice.total),
        "tax_amount": same_number(expected.tax_amount, invoice.tax_amount),
        "line_items": same_line_items(expected.line_items, invoice.line_items),
        "status": expected.status == status,
    }


_RAW_FIELD_MATCHERS: dict[str, Callable[[RawExtraction, RawExtraction], bool]] = {
    "supplier_name": lambda r, w: same_text(r.supplier_name, w.supplier_name),
    "invoice_number": lambda r, w: same_text(r.invoice_number, w.invoice_number),
    "invoice_date": lambda r, w: same_text(r.date_raw, w.date_raw),
    "currency": lambda r, w: same_text(r.currency_raw, w.currency_raw),
    "total": lambda r, w: same_number(r.total, w.total),
    "tax_amount": lambda r, w: same_number(r.tax_amount, w.tax_amount),
    "line_items": lambda r, w: _same_raw_lines(r.line_items, w.line_items),
}


def _same_raw_lines(a: Sequence[RawLineItem], b: Sequence[RawLineItem]) -> bool:
    return len(a) == len(b) and all(
        same_text(x.description, y.description)
        and same_number(x.quantity, y.quantity)
        and same_number(x.unit_price, y.unit_price)
        and same_number(x.amount, y.amount)
        for x, y in zip(a, b, strict=True)
    )


def _stage(field: str, raw: RawExtraction | None, as_written: RawExtraction | None) -> Stage:
    """extraction when the LLM output differs from a perfect transcription, else code."""
    if raw is None or as_written is None:
        return "unknown"
    if field == "status":
        raw_matches = all(matcher(raw, as_written) for matcher in _RAW_FIELD_MATCHERS.values())
    else:
        raw_matches = _RAW_FIELD_MATCHERS[field](raw, as_written)
    return "code" if raw_matches else "extraction"


def _expected_text(expected: ExpectedInvoice, field: str) -> str:
    if field == "line_items":
        return _lines_text(expected.line_items)
    return _value_text(getattr(expected, field))


def _actual_text(actual: ActualInvoice, field: str) -> str:
    if field == "status":
        return actual.status.value
    if actual.invoice is None:
        return "(extraction failed)"
    if field == "line_items":
        return _lines_text(actual.invoice.line_items)
    return _value_text(getattr(actual.invoice, field))


def _value_text(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _lines_text(lines: Sequence[ExpectedLineItem] | Sequence[LineItem]) -> str:
    if not lines:
        return "no lines"
    return "; ".join(
        f"{line.description} | {_value_text(line.quantity)} x {_value_text(line.unit_price)}"
        f" = {_value_text(line.amount)}"
        for line in lines
    )


def summarise(runs: Sequence[ItemRun]) -> RunSummary:
    comparisons = [run.comparison for run in runs]
    latencies = sorted(run.latency_ms for run in runs)
    cost_total = sum((run.cost_usd for run in runs), Decimal("0"))
    cost_mean = (cost_total / len(runs)).quantize(MICRO_USD, ROUND_HALF_UP) if runs else Decimal(0)
    causes = [c.cause_match for c in comparisons if c.cause_match is not None]
    return RunSummary(
        items=len(runs),
        field_correct={
            name: sum(c.field_scores[name] for c in comparisons) for name in SCORED_FIELDS
        },
        exact_matches=sum(c.exact_match for c in comparisons),
        false_accepts=sum(c.false_accept for c in comparisons),
        false_rejects=sum(c.false_reject for c in comparisons),
        cause_matches=sum(causes),
        cause_total=len(causes),
        cost_total_usd=cost_total.quantize(MICRO_USD, ROUND_HALF_UP),
        cost_mean_usd=cost_mean,
        latency_p50_ms=latencies[(len(latencies) - 1) // 2] if latencies else 0,
        latency_max_ms=latencies[-1] if latencies else 0,
        schema_failures=sum(run.schema_failures for run in runs),
        repair_retries=sum(run.attempts == 2 for run in runs),
        extraction_failures=sum(c.extraction_failed for c in comparisons),
    )
