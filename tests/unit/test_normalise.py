from datetime import date
from decimal import Decimal

import pytest

from app.domain.models import DateStatus, RawExtraction, RawLineItem, WarningCode
from app.normalise.currency import CURRENCY_MAP, map_currency
from app.normalise.dates import parse_invoice_date
from app.normalise.invoice import normalise_invoice
from app.normalise.money import field_label, quantise_money
from app.normalise.text import normalise_text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("", None),
        ("   \t\n ", None),
        ("  Acme   Supplies\tLtd ", "Acme Supplies Ltd"),
        ("ACME supplies", "ACME supplies"),
    ],
)
def test_normalise_text(value: str | None, expected: str | None) -> None:
    assert normalise_text(value) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("2026-10-05", date(2026, 10, 5)),
        ("03/11/2026", date(2026, 11, 3)),
        ("12.11.2026", date(2026, 11, 12)),
        ("05-10-2026", date(2026, 10, 5)),
        ("14 October 2026", date(2026, 10, 14)),
        ("18 November 2026", date(2026, 11, 18)),
        ("Oct 28, 2026", date(2026, 10, 28)),
        ("Oct. 28 2026", date(2026, 10, 28)),
        ("october 28, 2026", date(2026, 10, 28)),
        ("3 novembre 2026", date(2026, 11, 3)),
        ("1er février 2026", date(2026, 2, 1)),
        ("15 aout 2026", date(2026, 8, 15)),
        ("29/02/2028", date(2028, 2, 29)),
        ("  03/11/2026 ", date(2026, 11, 3)),
    ],
)
def test_written_dates_that_parse(written: str, expected: date) -> None:
    assert parse_invoice_date(written) == (expected, DateStatus.OK)


@pytest.mark.parametrize(
    "written",
    [
        "31/02/2026",
        "29/02/2027",
        "2026-13-01",
        "03/11/26",
        "14 October",
        "14 Octobre 2026x",
        "28 Smarch 2026",
        "next Tuesday",
        "2026/11/03",
    ],
)
def test_written_dates_that_are_invalid(written: str) -> None:
    assert parse_invoice_date(written) == (None, DateStatus.INVALID)


@pytest.mark.parametrize("written", [None, "", "  "])
def test_no_date_written_is_missing(written: str | None) -> None:
    assert parse_invoice_date(written) == (None, DateStatus.MISSING)


@pytest.mark.parametrize(("symbol", "code"), sorted(CURRENCY_MAP.items()))
def test_every_currency_symbol_in_the_map(symbol: str, code: str) -> None:
    assert map_currency(symbol) == code


@pytest.mark.parametrize(("written", "code"), [(" da ", "DZD"), ("us$", "USD"), ("Sr", "SAR")])
def test_currency_is_trimmed_and_upper_cased(written: str, code: str) -> None:
    assert map_currency(written) == code


@pytest.mark.parametrize("written", [None, "", "£", "GBP", "dollars"])
def test_unknown_or_missing_currency_is_none(written: str | None) -> None:
    assert map_currency(written) is None


def test_quantise_rounds_half_up_and_warns() -> None:
    value, warnings = quantise_money(Decimal("0.085"), "line_items[0].unit_price")

    assert value == Decimal("0.09")
    assert [w.code for w in warnings] == [WarningCode.PRECISION_LOST]
    assert warnings[0].field == "line_items[0].unit_price"
    assert warnings[0].message == "Line 1 unit price 0.085 was rounded to 0.09."


@pytest.mark.parametrize("written", ["1068", "1068.0", "1068.00", "-100.00"])
def test_quantise_without_change_gives_no_warning(written: str) -> None:
    value, warnings = quantise_money(Decimal(written), "total")

    assert value == Decimal(written)
    assert str(value).split(".")[1] == "00"
    assert warnings == []


def test_quantise_none() -> None:
    assert quantise_money(None, "tax_amount") == (None, [])


@pytest.mark.parametrize(
    ("field", "label"),
    [("total", "Total"), ("tax_amount", "Tax amount"), ("line_items[2].amount", "Line 3 amount")],
)
def test_field_label(field: str, label: str) -> None:
    assert field_label(field) == label


def raw_invoice(**overrides: object) -> RawExtraction:
    values: dict[str, object] = {
        "supplier_name": "  Sahara   Office Supplies ",
        "invoice_number": " INV-1 ",
        "date_raw": "03/11/2026",
        "currency_raw": " DA ",
        "total": Decimal("1000"),
        "tax_amount": None,
        "line_items": [
            RawLineItem(
                description="Paper  A4",
                quantity=Decimal("2.5"),
                unit_price=Decimal("400.004"),
                amount=Decimal("1000.00"),
            ),
            RawLineItem(
                description="Discount", quantity=None, unit_price=None, amount=Decimal("-0")
            ),
            RawLineItem(description="   ", quantity=None, unit_price=None, amount=None),
        ],
    }
    values.update(overrides)
    return RawExtraction.model_validate(values)


def test_normalise_invoice() -> None:
    invoice, warnings = normalise_invoice(raw_invoice())

    assert invoice.supplier_name == "Sahara Office Supplies"
    assert invoice.invoice_number == "INV-1"
    assert invoice.invoice_date == date(2026, 11, 3)
    assert invoice.invoice_date_raw == "03/11/2026"
    assert invoice.date_status == DateStatus.OK
    assert invoice.currency == "DZD"
    assert invoice.currency_raw == "DA"
    assert invoice.total == Decimal("1000.00")
    assert invoice.tax_amount is None
    assert [line.description for line in invoice.line_items] == ["Paper A4", "Discount", ""]
    assert invoice.line_items[0].quantity == Decimal("2.5")
    assert invoice.line_items[0].unit_price == Decimal("400.00")
    assert invoice.line_items[2].amount is None
    assert [(w.code, w.field) for w in warnings] == [
        (WarningCode.PRECISION_LOST, "line_items[0].unit_price")
    ]


def test_normalise_invoice_keeps_wrong_values_as_written() -> None:
    invoice, _ = normalise_invoice(
        raw_invoice(invoice_number=None, date_raw="31/02/2026", currency_raw="£")
    )

    assert invoice.invoice_number is None
    assert invoice.invoice_date is None
    assert invoice.invoice_date_raw == "31/02/2026"
    assert invoice.date_status == DateStatus.INVALID
    assert invoice.currency is None
    assert invoice.currency_raw == "£"
