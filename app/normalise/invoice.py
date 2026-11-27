from app.domain.models import Issue, LineItem, NormalisedInvoice, RawExtraction, RawLineItem
from app.normalise.currency import map_currency
from app.normalise.dates import parse_invoice_date
from app.normalise.money import quantise_money
from app.normalise.text import normalise_text


def normalise_invoice(raw: RawExtraction) -> tuple[NormalisedInvoice, list[Issue]]:
    """Turn values as written into typed values; returns the invoice and precision_lost warnings."""
    warnings: list[Issue] = []

    total, issues = quantise_money(raw.total, "total")
    warnings += issues
    tax_amount, issues = quantise_money(raw.tax_amount, "tax_amount")
    warnings += issues

    line_items: list[LineItem] = []
    for index, raw_line in enumerate(raw.line_items):
        line, issues = _normalise_line(raw_line, index)
        line_items.append(line)
        warnings += issues

    invoice_date, date_status = parse_invoice_date(raw.date_raw)
    invoice = NormalisedInvoice(
        supplier_name=normalise_text(raw.supplier_name),
        invoice_number=normalise_text(raw.invoice_number),
        invoice_date=invoice_date,
        invoice_date_raw=normalise_text(raw.date_raw),
        date_status=date_status,
        currency=map_currency(raw.currency_raw),
        currency_raw=normalise_text(raw.currency_raw),
        total=total,
        tax_amount=tax_amount,
        line_items=line_items,
    )
    return invoice, warnings


def _normalise_line(raw_line: RawLineItem, index: int) -> tuple[LineItem, list[Issue]]:
    unit_price, price_issues = quantise_money(
        raw_line.unit_price, f"line_items[{index}].unit_price"
    )
    amount, amount_issues = quantise_money(raw_line.amount, f"line_items[{index}].amount")
    line = LineItem(
        description=normalise_text(raw_line.description) or "",
        quantity=raw_line.quantity,
        unit_price=unit_price,
        amount=amount,
    )
    return line, price_issues + amount_issues
