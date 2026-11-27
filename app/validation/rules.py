from decimal import Decimal

from app.domain.models import Check, DateStatus, Issue, NormalisedInvoice, ReasonCode

RuleResult = tuple[Check, list[Issue]]

ZERO = Decimal("0.00")

_REQUIRED_FIELDS = ("supplier_name", "invoice_number", "invoice_date", "currency", "total")


def field_label(field: str) -> str:
    """Label used in rejection messages: "invoice_number" -> "invoice number"."""
    if field.startswith("line_items["):
        index = int(field[len("line_items[") : field.index("]")])
        return f"amount on line {index + 1}"
    return field.replace("_", " ")


def required_fields(invoice: NormalisedInvoice) -> RuleResult:
    """V-1: the brief's required fields, plus an amount on every line."""
    missing = [name for name in _REQUIRED_FIELDS if _is_missing(invoice, name)]
    missing += [
        f"line_items[{index}].amount"
        for index, line in enumerate(invoice.line_items)
        if line.amount is None
    ]
    issues = [_missing_field_issue(invoice, field) for field in missing]
    return Check(rule="required_fields", passed=not issues), issues


def _is_missing(invoice: NormalisedInvoice, field: str) -> bool:
    if field == "invoice_date":
        return invoice.date_status == DateStatus.MISSING
    return getattr(invoice, field) is None


def _missing_field_issue(invoice: NormalisedInvoice, field: str) -> Issue:
    label = field_label(field)
    if field == "currency" and invoice.currency_raw is not None:
        label = f"{label} (unknown symbol '{invoice.currency_raw}')"
    return Issue(
        code=ReasonCode.MISSING_FIELD, field=field, message=f"Required field missing: {label}."
    )


def invoice_date_valid(invoice: NormalisedInvoice) -> RuleResult:
    """V-2: a written date must be a real calendar date; no written date is V-1's case."""
    if invoice.date_status != DateStatus.INVALID:
        return Check(rule="invoice_date_valid", passed=True), []
    issue = Issue(
        code=ReasonCode.INVOICE_DATE_INVALID,
        field="invoice_date",
        message=f"Invoice date is not a valid date (written: {invoice.invoice_date_raw}).",
    )
    return Check(rule="invoice_date_valid", passed=False), [issue]


def totals_match(invoice: NormalisedInvoice) -> RuleResult:
    """V-3: lines plus tax equal the stated total, exactly; skipped when an amount is missing."""
    amounts = [line.amount for line in invoice.line_items]
    if invoice.total is None or None in amounts:
        return Check(rule="totals_match", passed=None), []
    lines = sum((amount for amount in amounts if amount is not None), ZERO)
    tax = invoice.tax_amount if invoice.tax_amount is not None else ZERO
    computed = lines + tax
    if computed == invoice.total:
        return Check(rule="totals_match", passed=True), []
    issue = Issue(
        code=ReasonCode.TOTALS_MISMATCH,
        field="total",
        message=(
            "Line items plus tax do not add up to the stated total: "
            f"{lines:.2f} + {tax:.2f} = {computed:.2f}, stated {invoice.total:.2f}, "
            f"difference {computed - invoice.total:.2f}."
        ),
    )
    return Check(rule="totals_match", passed=False), [issue]
