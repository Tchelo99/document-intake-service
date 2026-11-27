from decimal import ROUND_HALF_UP, Decimal

from app.domain.models import Issue, NormalisedInvoice, WarningCode

CENT = Decimal("0.01")


def line_arithmetic(invoice: NormalisedInvoice) -> list[Issue]:
    """W-1: quantity x unit price differs from the line amount (D-002: never a rejection)."""
    issues: list[Issue] = []
    for index, line in enumerate(invoice.line_items):
        if line.quantity is None or line.unit_price is None or line.amount is None:
            continue
        product = (line.quantity * line.unit_price).quantize(CENT, rounding=ROUND_HALF_UP)
        if product != line.amount:
            issues.append(
                Issue(
                    code=WarningCode.LINE_ARITHMETIC,
                    field=f"line_items[{index}].amount",
                    message=(
                        f"Line {index + 1}: {line.quantity} x {line.unit_price} = {product}, "
                        f"stated {line.amount}."
                    ),
                )
            )
    return issues


def tax_missing(invoice: NormalisedInvoice) -> list[Issue]:
    """W-2: no tax amount stated; totals_match counts it as 0.00."""
    if invoice.tax_amount is not None:
        return []
    return [
        Issue(
            code=WarningCode.TAX_MISSING,
            field="tax_amount",
            message="No tax amount stated; counted as 0.00.",
        )
    ]
