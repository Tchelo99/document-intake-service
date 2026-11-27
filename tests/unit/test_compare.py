from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from app.domain.models import (
    DateStatus,
    InvoiceStatus,
    Issue,
    LineItem,
    NormalisedInvoice,
    RawExtraction,
    RawLineItem,
    ReasonCode,
)
from app.eval.compare import (
    EXPECTED_CAUSES,
    SCORED_FIELDS,
    ActualInvoice,
    ItemComparison,
    ItemRun,
    compare_item,
    reason_key,
    same_date,
    same_line_items,
    same_number,
    same_text,
    summarise,
)
from app.eval.samples import ExpectedInvoice, ExpectedLineItem, Sample, load_samples

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "data" / "samples"


def expected_invoice(**changes: object) -> ExpectedInvoice:
    base = ExpectedInvoice(
        file="invoice_xx.txt",
        status=InvoiceStatus.ACCEPTED,
        rejection_reason=None,
        supplier_name="Acme Supplies Ltd",
        invoice_number="INV-001",
        invoice_date=date(2026, 11, 3),
        currency="EUR",
        total=Decimal("120.0"),
        tax_amount=Decimal("20.0"),
        line_items=[
            ExpectedLineItem(
                description="Paper",
                quantity=Decimal("2"),
                unit_price=Decimal("50.0"),
                amount=Decimal("100.0"),
            )
        ],
    )
    return base.model_copy(update=changes)


def normalised_invoice(**changes: object) -> NormalisedInvoice:
    base = NormalisedInvoice(
        supplier_name="Acme Supplies Ltd",
        invoice_number="INV-001",
        invoice_date=date(2026, 11, 3),
        invoice_date_raw="03/11/2026",
        date_status=DateStatus.OK,
        currency="EUR",
        currency_raw="€",
        total=Decimal("120.00"),
        tax_amount=Decimal("20.00"),
        line_items=[
            LineItem(
                description="Paper",
                quantity=Decimal("2"),
                unit_price=Decimal("50.00"),
                amount=Decimal("100.00"),
            )
        ],
    )
    return base.model_copy(update=changes)


def raw_extraction(**changes: object) -> RawExtraction:
    base = RawExtraction(
        supplier_name="Acme Supplies Ltd",
        invoice_number="INV-001",
        date_raw="03/11/2026",
        currency_raw="€",
        total=Decimal("120.00"),
        tax_amount=Decimal("20.00"),
        line_items=[
            RawLineItem(
                description="Paper",
                quantity=Decimal("2"),
                unit_price=Decimal("50.00"),
                amount=Decimal("100.00"),
            )
        ],
    )
    return base.model_copy(update=changes)


def sample(**changes: object) -> Sample:
    expected = expected_invoice(**changes)
    return Sample(file=expected.file, text="", expected=expected)


def accepted(invoice: NormalisedInvoice | None = None) -> ActualInvoice:
    return ActualInvoice(
        status=InvoiceStatus.ACCEPTED,
        invoice=invoice or normalised_invoice(),
        reason_keys=frozenset(),
    )


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (Decimal("545.1"), Decimal("545.10"), True),
        (Decimal("1842.3"), Decimal("1842.30"), True),
        (Decimal("12"), Decimal("12.00"), True),
        (Decimal("100.00"), Decimal("100.01"), False),
        (None, None, True),
        (None, Decimal("0.00"), False),
        (Decimal("0.00"), None, False),
    ],
)
def test_same_number(a: Decimal | None, b: Decimal | None, expected: bool) -> None:
    assert same_number(a, b) is expected


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("Acme  Supplies\tLtd ", "Acme Supplies Ltd", True),
        ("Acme", "acme", False),
        (None, None, True),
        (None, "", False),
        ("", None, False),
    ],
)
def test_same_text(a: str | None, b: str | None, expected: bool) -> None:
    assert same_text(a, b) is expected


def test_same_date() -> None:
    assert same_date(date(2026, 11, 3), date(2026, 11, 3))
    assert same_date(None, None)
    assert not same_date(None, date(2026, 11, 3))


def test_same_line_items_count_and_order() -> None:
    first = LineItem(
        description="A", quantity=Decimal("1"), unit_price=Decimal("1"), amount=Decimal("1")
    )
    second = LineItem(
        description="B", quantity=Decimal("1"), unit_price=Decimal("2"), amount=Decimal("2")
    )
    expected = [
        ExpectedLineItem(
            description=line.description,
            quantity=line.quantity or Decimal(0),
            unit_price=line.unit_price or Decimal(0),
            amount=line.amount or Decimal(0),
        )
        for line in (first, second)
    ]

    assert same_line_items(expected, [first, second])
    assert not same_line_items(expected, [second, first])
    assert not same_line_items(expected, [first])
    assert same_line_items([], [])


def test_reason_keys() -> None:
    assert reason_key(Issue(code=ReasonCode.TOTALS_MISMATCH, field="total", message="")) == (
        "totals_mismatch"
    )
    assert (
        reason_key(Issue(code=ReasonCode.MISSING_FIELD, field="invoice_number", message=""))
        == "missing_field:invoice_number"
    )


def test_perfect_item_matches_every_field() -> None:
    comparison = compare_item(sample(), accepted(), raw_extraction(), raw_extraction())

    assert comparison.field_scores == dict.fromkeys(SCORED_FIELDS, True)
    assert comparison.exact_match
    assert comparison.cause_match is None
    assert not comparison.false_accept
    assert not comparison.false_reject
    assert comparison.misses == []


def test_extraction_miss_is_attributed_to_extraction() -> None:
    actual = accepted(normalised_invoice(total=Decimal("125.00")))
    raw = raw_extraction(total=Decimal("125.00"))

    comparison = compare_item(sample(), actual, raw, raw_extraction())

    assert comparison.field_scores["total"] is False
    assert not comparison.exact_match
    [miss] = comparison.misses
    assert (miss.field, miss.expected, miss.actual, miss.stage) == (
        "total",
        "120.00",
        "125.00",
        "extraction",
    )


def test_code_miss_is_attributed_to_code() -> None:
    actual = accepted(normalised_invoice(currency="USD"))

    comparison = compare_item(sample(), actual, raw_extraction(), raw_extraction())

    [miss] = comparison.misses
    assert (miss.field, miss.stage) == ("currency", "code")


def test_stage_unknown_without_fixtures() -> None:
    actual = accepted(normalised_invoice(currency="USD"))

    comparison = compare_item(sample(), actual, None, None)

    assert comparison.misses[0].stage == "unknown"


def test_line_items_miss_text() -> None:
    actual = accepted(normalised_invoice(line_items=[]))

    comparison = compare_item(sample(), actual, raw_extraction(), raw_extraction())

    [miss] = comparison.misses
    assert miss.field == "line_items"
    assert miss.expected == "Paper | 2.00 x 50.00 = 100.00"
    assert miss.actual == "no lines"


def test_false_accept_and_cause_mismatch() -> None:
    expected_rejected = sample(
        status=InvoiceStatus.REJECTED,
        rejection_reason="Line items plus tax do not add up to the stated total.",
    )

    comparison = compare_item(expected_rejected, accepted(), None, None)

    assert comparison.false_accept
    assert not comparison.false_reject
    assert comparison.cause_match is False
    assert comparison.field_scores["status"] is False


def test_cause_match_compares_the_set_of_keys() -> None:
    expected_rejected = sample(
        status=InvoiceStatus.REJECTED,
        invoice_number=None,
        rejection_reason="Required field missing: invoice number.",
    )
    invoice = normalised_invoice(invoice_number=None)

    def rejected(keys: set[str]) -> ActualInvoice:
        return ActualInvoice(
            status=InvoiceStatus.REJECTED, invoice=invoice, reason_keys=frozenset(keys)
        )

    exact = compare_item(expected_rejected, rejected({"missing_field:invoice_number"}), None, None)
    extra = compare_item(
        expected_rejected,
        rejected({"missing_field:invoice_number", "totals_mismatch"}),
        None,
        None,
    )

    assert exact.cause_match is True
    assert exact.exact_match
    assert extra.cause_match is False


def test_false_reject() -> None:
    actual = ActualInvoice(
        status=InvoiceStatus.REJECTED,
        invoice=normalised_invoice(),
        reason_keys=frozenset({"totals_mismatch"}),
    )

    comparison = compare_item(sample(), actual, None, None)

    assert comparison.false_reject
    assert comparison.cause_match is None


def test_unknown_expected_reason_raises() -> None:
    unknown = sample(status=InvoiceStatus.REJECTED, rejection_reason="Something else.")

    with pytest.raises(KeyError):
        compare_item(unknown, accepted(), None, None)


def test_failed_item_misses_every_field() -> None:
    failed = ActualInvoice(status=InvoiceStatus.FAILED, invoice=None, reason_keys=frozenset())
    expected_rejected = sample(
        status=InvoiceStatus.REJECTED, rejection_reason="Invoice date is not a valid date."
    )

    comparison = compare_item(expected_rejected, failed, None, None)

    assert comparison.extraction_failed
    assert comparison.field_scores == dict.fromkeys(SCORED_FIELDS, False)
    assert comparison.cause_match is False
    assert not comparison.false_accept
    assert {miss.actual for miss in comparison.misses} == {"(extraction failed)", "failed"}


def item_run(comparison: ItemComparison, cost: str, latency_ms: int, attempts: int = 1) -> ItemRun:
    return ItemRun(
        comparison=comparison,
        invoice_id=uuid4(),
        cost_usd=Decimal(cost),
        latency_ms=latency_ms,
        attempts=attempts,
        schema_failures=attempts - 1,
    )


def test_summarise() -> None:
    perfect = compare_item(sample(), accepted(), None, None)
    false_accept = compare_item(
        sample(
            status=InvoiceStatus.REJECTED,
            rejection_reason="Invoice date is not a valid date.",
        ),
        accepted(),
        None,
        None,
    )
    runs = [
        item_run(perfect, "0.000100", 400),
        item_run(perfect, "0.000200", 100, attempts=2),
        item_run(false_accept, "0.000050", 300),
        item_run(perfect, "0.000001", 200),
    ]

    summary = summarise(runs)

    assert summary.items == 4
    assert summary.field_correct["status"] == 3
    assert summary.field_correct["total"] == 4
    assert summary.exact_matches == 3
    assert summary.false_accepts == 1
    assert summary.false_rejects == 0
    assert (summary.cause_matches, summary.cause_total) == (0, 1)
    assert summary.cost_total_usd == Decimal("0.000351")
    assert summary.cost_mean_usd == Decimal("0.000088")
    assert summary.latency_p50_ms == 200
    assert summary.latency_max_ms == 400
    assert summary.schema_failures == 1
    assert summary.repair_retries == 1
    assert summary.extraction_failures == 0


def test_summarise_odd_count_median() -> None:
    perfect = compare_item(sample(), accepted(), None, None)

    summary = summarise([item_run(perfect, "0", ms) for ms in (300, 100, 200)])

    assert summary.latency_p50_ms == 200


def test_load_samples_reads_all_ten_in_order() -> None:
    samples = load_samples(SAMPLES_DIR)

    assert [s.file for s in samples] == [f"invoice_{n:02d}.txt" for n in range(1, 11)]
    assert all(s.text.strip() for s in samples)
    assert samples[0].expected.total == Decimal("1842.3")
    assert samples[0].expected.line_items[0].quantity == Decimal("12")


def test_every_expected_rejection_reason_has_a_cause() -> None:
    reasons = {s.expected.rejection_reason for s in load_samples(SAMPLES_DIR)} - {None}

    assert reasons == set(EXPECTED_CAUSES)
