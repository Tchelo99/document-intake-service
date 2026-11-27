import re
from decimal import ROUND_HALF_UP, Decimal

from app.domain.models import Issue, WarningCode

CENT = Decimal("0.01")
_LINE_FIELD = re.compile(r"line_items\[(?P<index>\d+)\]\.(?P<name>\w+)")


def quantise_money(value: Decimal | None, field: str) -> tuple[Decimal | None, list[Issue]]:
    """Quantise to 2 places, half up (N-8); a value changed by rounding warns precision_lost."""
    if value is None:
        return None, []
    quantised = value.quantize(CENT, rounding=ROUND_HALF_UP)
    if quantised == value:
        return quantised, []
    warning = Issue(
        code=WarningCode.PRECISION_LOST,
        field=field,
        message=f"{field_label(field)} {value} was rounded to {quantised}.",
    )
    return quantised, [warning]


def field_label(field: str) -> str:
    """Human label for a field path.

    "tax_amount" -> "Tax amount", "line_items[1].amount" -> "Line 2 amount".
    """
    line = _LINE_FIELD.fullmatch(field)
    if line:
        return f"Line {int(line['index']) + 1} {line['name'].replace('_', ' ')}"
    return field.replace("_", " ").capitalize()
