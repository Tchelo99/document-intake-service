from datetime import date
from decimal import Decimal

from app.domain.models import (
    Check,
    DateStatus,
    InvoiceStatus,
    Issue,
    LineItem,
    NormalisedInvoice,
    ReasonCode,
    WarningCode,
)
from app.validation.rules import invoice_date_valid, required_fields, totals_match
from app.validation.validate import RULE_LABELS, RULES, validate
from app.validation.warnings import line_arithmetic, tax_missing


def line(
    amount: str | None,
    quantity: str | None = "1",
    unit_price: str | None = None,
    description: str = "Item",
) -> LineItem:
    return LineItem(
        description=description,
        quantity=Decimal(quantity) if quantity is not None else None,
        unit_price=Decimal(unit_price if unit_price is not None else amount or "0"),
        amount=Decimal(amount) if amount is not None else None,
    )


def make_invoice(**changes: object) -> NormalisedInvoice:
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
        line_items=[line("60.00"), line("40.00")],
    )
    return base.model_copy(update=changes)


def test_valid_invoice_passes_every_rule() -> None:
    outcome = validate(make_invoice(), [])

    assert outcome.status == InvoiceStatus.ACCEPTED
    assert outcome.rejection_reasons == []
    assert outcome.warnings == []
    assert outcome.checks == [
        Check(rule="required_fields", passed=True),
        Check(rule="invoice_date_valid", passed=True),
        Check(rule="totals_match", passed=True),
    ]


def test_every_rule_has_a_label() -> None:
    assert [rule.__name__ for rule in RULES] == list(RULE_LABELS)


def test_missing_invoice_number() -> None:
    check, issues = required_fields(make_invoice(invoice_number=None))

    assert check.passed is False
    assert issues == [
        Issue(
            code=ReasonCode.MISSING_FIELD,
            field="invoice_number",
            message="Required field missing: invoice number.",
        )
    ]


def test_missing_fields_are_reported_in_order() -> None:
    invoice = make_invoice(
        supplier_name=None,
        invoice_date=None,
        invoice_date_raw=None,
        date_status=DateStatus.MISSING,
        total=None,
    )

    _, issues = required_fields(invoice)

    assert [issue.field for issue in issues] == ["supplier_name", "invoice_date", "total"]
    assert issues[1].message == "Required field missing: invoice date."


def test_unknown_currency_symbol_names_the_symbol() -> None:
    _, issues = required_fields(make_invoice(currency=None, currency_raw="£"))

    assert issues == [
        Issue(
            code=ReasonCode.MISSING_FIELD,
            field="currency",
            message="Required field missing: currency (unknown symbol '£').",
        )
    ]


def test_missing_currency_without_symbol() -> None:
    _, issues = required_fields(make_invoice(currency=None, currency_raw=None))

    assert issues[0].message == "Required field missing: currency."


def test_missing_line_amount() -> None:
    invoice = make_invoice(line_items=[line("60.00"), line(None, unit_price="40.00")])

    check, issues = required_fields(invoice)

    assert check.passed is False
    assert issues == [
        Issue(
            code=ReasonCode.MISSING_FIELD,
            field="line_items[1].amount",
            message="Required field missing: amount on line 2.",
        )
    ]


def test_invalid_date_is_reported_by_v2_not_v1() -> None:
    invoice = make_invoice(
        invoice_date=None, invoice_date_raw="31/02/2026", date_status=DateStatus.INVALID
    )

    required_check, required_issues = required_fields(invoice)
    date_check, date_issues = invoice_date_valid(invoice)

    assert required_check.passed is True
    assert required_issues == []
    assert date_check.passed is False
    assert date_issues == [
        Issue(
            code=ReasonCode.INVOICE_DATE_INVALID,
            field="invoice_date",
            message="Invoice date is not a valid date (written: 31/02/2026).",
        )
    ]


def test_missing_date_passes_v2() -> None:
    invoice = make_invoice(invoice_date=None, invoice_date_raw=None, date_status=DateStatus.MISSING)

    check, issues = invoice_date_valid(invoice)

    assert check.passed is True
    assert issues == []


def test_totals_mismatch_message() -> None:
    invoice = make_invoice(
        total=Decimal("4539.00"),
        tax_amount=Decimal("579.00"),
        line_items=[line("2900.00"), line("960.00")],
    )

    check, issues = totals_match(invoice)

    assert check.passed is False
    assert issues == [
        Issue(
            code=ReasonCode.TOTALS_MISMATCH,
            field="total",
            message=(
                "Line items plus tax do not add up to the stated total: "
                "3860.00 + 579.00 = 4439.00, stated 4539.00, difference -100.00."
            ),
        )
    ]


def test_totals_match_is_exact_to_the_cent() -> None:
    check, _ = totals_match(make_invoice(total=Decimal("120.01")))

    assert check.passed is False


def test_negative_discount_line_counts_in_the_sum() -> None:
    invoice = make_invoice(
        total=Decimal("740.40"),
        tax_amount=Decimal("123.40"),
        line_items=[line("592.00"), line("75.00"), line("-50.00")],
    )

    check, issues = totals_match(invoice)

    assert check.passed is True
    assert issues == []


def test_null_tax_counts_as_zero() -> None:
    invoice = make_invoice(total=Decimal("100.00"), tax_amount=None)

    check, _ = totals_match(invoice)

    assert check.passed is True


def test_no_line_items_sum_to_zero() -> None:
    invoice = make_invoice(total=Decimal("20.00"), tax_amount=Decimal("20.00"), line_items=[])

    check, _ = totals_match(invoice)

    assert check.passed is True


def test_totals_skipped_when_total_missing() -> None:
    check, issues = totals_match(make_invoice(total=None))

    assert check == Check(rule="totals_match", passed=None)
    assert issues == []


def test_totals_skipped_when_a_line_amount_is_missing() -> None:
    invoice = make_invoice(line_items=[line("60.00"), line(None, unit_price="40.00")])

    check, _ = totals_match(invoice)

    assert check.passed is None


def test_all_failures_are_reported_together() -> None:
    invoice = make_invoice(
        invoice_number=None,
        invoice_date=None,
        invoice_date_raw="31/02/2026",
        date_status=DateStatus.INVALID,
        total=Decimal("999.00"),
    )

    outcome = validate(invoice, [])

    assert outcome.status == InvoiceStatus.REJECTED
    assert [issue.code for issue in outcome.rejection_reasons] == [
        ReasonCode.MISSING_FIELD,
        ReasonCode.INVOICE_DATE_INVALID,
        ReasonCode.TOTALS_MISMATCH,
    ]
    assert [check.passed for check in outcome.checks] == [False, False, False]


def test_skipped_check_alone_does_not_reject() -> None:
    outcome = validate(make_invoice(total=None), [])

    assert outcome.status == InvoiceStatus.REJECTED
    assert [check.passed for check in outcome.checks] == [False, True, None]


def test_line_arithmetic_warning() -> None:
    invoice = make_invoice(line_items=[line("100.00", quantity="3", unit_price="20.00")])

    assert line_arithmetic(invoice) == [
        Issue(
            code=WarningCode.LINE_ARITHMETIC,
            field="line_items[0].amount",
            message="Line 1: 3 x 20.00 = 60.00, stated 100.00.",
        )
    ]


def test_line_arithmetic_rounds_half_up_before_comparing() -> None:
    invoice = make_invoice(line_items=[line("16.10", quantity="7", unit_price="2.30")])

    assert line_arithmetic(invoice) == []


def test_line_arithmetic_skips_lines_without_quantity() -> None:
    invoice = make_invoice(line_items=[line("100.00", quantity=None, unit_price="20.00")])

    assert line_arithmetic(invoice) == []


def test_tax_missing_warning() -> None:
    assert tax_missing(make_invoice(tax_amount=None)) == [
        Issue(
            code=WarningCode.TAX_MISSING,
            field="tax_amount",
            message="No tax amount stated; counted as 0.00.",
        )
    ]
    assert tax_missing(make_invoice(tax_amount=Decimal("0.00"))) == []


def test_warnings_never_change_the_status() -> None:
    precision = Issue(
        code=WarningCode.PRECISION_LOST,
        field="line_items[0].unit_price",
        message="Line 1 unit price 0.085 was rounded to 0.09.",
    )
    invoice = make_invoice(
        total=Decimal("100.00"),
        tax_amount=None,
        line_items=[line("100.00", quantity="3", unit_price="20.00")],
    )

    outcome = validate(invoice, [precision])

    assert outcome.status == InvoiceStatus.ACCEPTED
    assert [issue.code for issue in outcome.warnings] == [
        WarningCode.LINE_ARITHMETIC,
        WarningCode.TAX_MISSING,
        WarningCode.PRECISION_LOST,
    ]
