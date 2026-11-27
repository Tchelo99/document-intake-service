from decimal import Decimal
from pathlib import Path
from uuid import UUID

from app.domain.models import InvoiceStatus
from app.eval.compare import SCORED_FIELDS, ItemRun, actual_from_processed, compare_item, summarise
from app.eval.samples import Sample, load_as_written, load_samples
from app.normalise.invoice import normalise_invoice
from app.storage.repository import EvalItem, apply_summary, eval_result_row
from app.storage.tables import EvalRunRow
from app.validation.validate import validate
from tests.unit.test_repository import processed

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = {sample.file: sample for sample in load_samples(ROOT / "data" / "samples")}
AS_WRITTEN = load_as_written(ROOT / "tests" / "fixtures" / "as_written")


def eval_item(sample: Sample, invoice_id: UUID) -> EvalItem:
    raw = AS_WRITTEN[sample.file]
    invoice, warnings = normalise_invoice(raw)
    outcome = validate(invoice, warnings)
    record = processed(
        status=outcome.status, invoice=invoice, rejection_reasons=outcome.rejection_reasons
    )
    run = ItemRun(
        comparison=compare_item(sample, actual_from_processed(record), raw, raw),
        invoice_id=invoice_id,
        cost_usd=Decimal("0.000300"),
        latency_ms=1000,
        attempts=1,
        schema_failures=0,
    )
    return EvalItem(run=run, expected=sample.expected, status=outcome.status, invoice=invoice)


def test_result_row_keeps_expected_actual_and_scores() -> None:
    item = eval_item(SAMPLES["invoice_04.txt"], UUID(int=4))

    row = eval_result_row(item)

    assert row.file == "invoice_04.txt"
    assert row.invoice_id == UUID(int=4)
    assert row.expected["status"] == "rejected"
    assert Decimal(str(row.expected["total"])) == Decimal("4539.00")
    assert row.actual is not None
    assert row.actual["status"] == "rejected"
    assert row.actual["currency"] == "SAR"
    assert row.field_scores == dict.fromkeys(SCORED_FIELDS, True)
    assert row.exact_match is True
    assert row.cause_match is True
    assert row.misses == []


def test_failed_item_has_status_only() -> None:
    item = eval_item(SAMPLES["invoice_01.txt"], UUID(int=1))
    failed = EvalItem(
        run=item.run, expected=item.expected, status=InvoiceStatus.FAILED, invoice=None
    )

    assert eval_result_row(failed).actual == {"status": "failed"}


def test_misses_are_stored_as_json_objects() -> None:
    item = eval_item(SAMPLES["invoice_01.txt"], UUID(int=1))
    assert item.invoice is not None
    wrong = item.invoice.model_copy(update={"supplier_name": "Someone Else"})
    record = processed(status=InvoiceStatus.ACCEPTED, invoice=wrong, rejection_reasons=[])
    comparison = compare_item(SAMPLES["invoice_01.txt"], actual_from_processed(record), None, None)
    run = ItemRun(
        comparison=comparison,
        invoice_id=None,
        cost_usd=Decimal(0),
        latency_ms=1,
        attempts=1,
        schema_failures=0,
    )

    row = eval_result_row(
        EvalItem(run=run, expected=item.expected, status=InvoiceStatus.ACCEPTED, invoice=wrong)
    )

    assert row.misses == [
        {
            "field": "supplier_name",
            "expected": SAMPLES["invoice_01.txt"].expected.supplier_name,
            "actual": "Someone Else",
            "stage": "unknown",
        }
    ]


def test_summary_fills_the_run_row() -> None:
    items = [eval_item(sample, UUID(int=index)) for index, sample in enumerate(SAMPLES.values())]
    row = EvalRunRow()

    apply_summary(row, summarise([item.run for item in items]))

    assert row.field_accuracy["total"] == {"correct": 10, "total": 10}
    assert set(row.field_accuracy) == set(SCORED_FIELDS)
    assert row.exact_match_rate == Decimal("1.0000")
    assert row.false_accepts == 0
    assert row.cause_matches == 3
    assert row.cause_total == 3
    assert row.cost_total_usd == Decimal("0.003000")
    assert row.cost_mean_usd == Decimal("0.000300")
    assert row.latency_p50_ms == 1000
