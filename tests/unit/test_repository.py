import re
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from app.domain.models import (
    FAILURE_MESSAGES,
    Check,
    DateStatus,
    FailureCode,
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
from app.storage.repository import invoice_to_row, row_to_processed
from app.storage.tables import Base

ROOT = Path(__file__).resolve().parents[2]
RAW_TEXT = "INVOICE\nTotal: 4539.00\n"
CALL = LLMCall(
    content='{"total": "4539.00"}',
    usage=TokenUsage(input_cache_hit=768, input_cache_miss=300, output=170),
    model_returned="deepseek-flash",
    latency_ms=900,
)


def invoice(**changes: object) -> NormalisedInvoice:
    values: dict[str, object] = {
        "supplier_name": "Gulf Office Supplies",
        "invoice_number": "INV-0004",
        "invoice_date": date(2026, 10, 14),
        "invoice_date_raw": "14 October 2026",
        "date_status": DateStatus.OK,
        "currency": "SAR",
        "currency_raw": "SR",
        "total": Decimal("4539.00"),
        "tax_amount": Decimal("579.00"),
        "line_items": [
            LineItem(
                description="Paper A4",
                quantity=Decimal("12.5"),
                unit_price=Decimal("20.00"),
                amount=Decimal("250.00"),
            ),
            LineItem(
                description="Discount", quantity=None, unit_price=None, amount=Decimal("-10.00")
            ),
        ],
    }
    values.update(changes)
    return NormalisedInvoice.model_validate(values)


def processed(**changes: object) -> ProcessedInvoice:
    values: dict[str, object] = {
        "id": UUID("9a7b0000-0000-4000-8000-000000000001"),
        "created_at": datetime(2026, 11, 27, 13, 5, tzinfo=UTC),
        "source": Source.API,
        "source_name": "invoice_04.txt",
        "status": InvoiceStatus.REJECTED,
        "invoice": invoice(),
        "rejection_reasons": [
            Issue(code="totals_mismatch", field="total", message="Do not add up."),
        ],
        "warnings": [Issue(code="tax_missing", field="tax_amount", message="No tax.")],
        "checks": [
            Check(rule="required_fields", passed=True),
            Check(rule="totals_match", passed=False),
        ],
        "error_code": None,
        "error_message": None,
        "error_details": None,
        "model": "deepseek-flash",
        "model_returned": "deepseek-flash",
        "prompt_version": "v1",
        "attempts": 1,
        "tokens": CALL.usage,
        "cost_usd": Decimal("0.000272"),
        "latency_ms": 1200,
        "llm_latency_ms": 900,
        "trace_id": "abc123",
    }
    values.update(changes)
    return ProcessedInvoice.model_validate(values)


def failed(code: FailureCode, error: str) -> ProcessedInvoice:
    return processed(
        status=InvoiceStatus.FAILED,
        invoice=None,
        rejection_reasons=[],
        warnings=[],
        checks=[],
        error_code=code.value,
        error_message=FAILURE_MESSAGES[code],
        error_details=failure_details(code, 2, error),
        attempts=2,
    )


def round_trip(record: ProcessedInvoice) -> ProcessedInvoice:
    return row_to_processed(invoice_to_row(record, RAW_TEXT, [CALL], None))


def test_rejected_invoice_round_trips() -> None:
    record = processed()

    assert round_trip(record) == record


def test_line_items_keep_their_order() -> None:
    row = invoice_to_row(processed(), RAW_TEXT, [CALL], None)

    assert [(line.position, line.description) for line in row.line_items] == [
        (0, "Paper A4"),
        (1, "Discount"),
    ]


def test_invalid_and_missing_dates_round_trip() -> None:
    invalid = processed(
        invoice=invoice(
            invoice_date=None, invoice_date_raw="31/02/2026", date_status=DateStatus.INVALID
        )
    )
    missing = processed(
        invoice=invoice(invoice_date=None, invoice_date_raw=None, date_status=DateStatus.MISSING)
    )

    assert round_trip(invalid) == invalid
    assert round_trip(missing) == missing


def test_extraction_failed_round_trips() -> None:
    record = failed(FailureCode.EXTRACTION_FAILED, "total: Input should be a valid decimal")
    row = invoice_to_row(record, RAW_TEXT, [CALL, CALL], None)

    assert row.extraction_error == "total: Input should be a valid decimal"
    assert row.line_items == []
    assert row_to_processed(row) == record


def test_llm_unavailable_round_trips() -> None:
    record = failed(FailureCode.LLM_UNAVAILABLE, "timeout after 30 s")

    assert round_trip(record).error_details == {"reason": "timeout after 30 s"}
    assert round_trip(record) == record


def test_row_keeps_the_audit_fields() -> None:
    row = invoice_to_row(processed(), RAW_TEXT, [CALL], UUID(int=7))

    assert row.raw_text == RAW_TEXT
    assert row.text_sha256 == text_sha256(RAW_TEXT)
    assert row.eval_run_id == UUID(int=7)
    assert row.raw_llm_outputs == [
        {
            "content": '{"total": "4539.00"}',
            "usage": {"input_cache_hit": 768, "input_cache_miss": 300, "output": 170},
            "model_returned": "deepseek-flash",
            "latency_ms": 900,
        }
    ]
    assert row.rejection_reasons == [
        {"code": "totals_mismatch", "field": "total", "message": "Do not add up."}
    ]
    assert row.checks[1] == {"rule": "totals_match", "passed": False}


def ddl_columns() -> dict[str, list[str]]:
    sql = (ROOT / "db" / "init.sql").read_text(encoding="utf-8")
    tables = {}
    for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", sql, flags=re.DOTALL):
        lines = [line.strip() for line in body.strip().splitlines()]
        tables[name] = [line.split()[0] for line in lines if not line.startswith("UNIQUE")]
    return tables


def test_orm_columns_match_init_sql() -> None:
    orm = {
        name: [column.name for column in table.columns]
        for name, table in Base.metadata.tables.items()
    }

    assert orm == ddl_columns()
