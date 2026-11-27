import re
from datetime import date

from app.domain.models import DateStatus
from app.normalise.text import normalise_text

MONTHS: dict[str, int] = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
    "janvier": 1,
    "février": 2,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "août": 8,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "décembre": 12,
    "decembre": 12,
}

_MONTH = r"(?P<month>[^\W\d_]+)\.?"
_ISO = re.compile(r"(?P<year>\d{4})-(?P<month>\d{1,2})-(?P<day>\d{1,2})")
_DAY_FIRST = re.compile(r"(?P<day>\d{1,2})[/.\-](?P<month>\d{1,2})[/.\-](?P<year>\d{4})")
_DAY_MONTH_NAME = re.compile(
    rf"(?P<day>\d{{1,2}})(?:er)? {_MONTH} (?P<year>\d{{4}})", re.IGNORECASE
)
_MONTH_NAME_DAY = re.compile(rf"{_MONTH} (?P<day>\d{{1,2}}),? (?P<year>\d{{4}})", re.IGNORECASE)


def parse_invoice_date(date_raw: str | None) -> tuple[date | None, DateStatus]:
    """Parse a date as written (N-2 to N-6).

    Numeric dates are day first (D-003); nothing is guessed.
    """
    text = normalise_text(date_raw)
    if text is None:
        return None, DateStatus.MISSING

    parts = _match_numeric(text) or _match_month_name(text)
    if parts is None:
        return None, DateStatus.INVALID

    year, month, day = parts
    try:
        return date(year, month, day), DateStatus.OK
    except ValueError:
        return None, DateStatus.INVALID


def _match_numeric(text: str) -> tuple[int, int, int] | None:
    for pattern in (_ISO, _DAY_FIRST):
        found = pattern.fullmatch(text)
        if found:
            return int(found["year"]), int(found["month"]), int(found["day"])
    return None


def _match_month_name(text: str) -> tuple[int, int, int] | None:
    for pattern in (_DAY_MONTH_NAME, _MONTH_NAME_DAY):
        found = pattern.fullmatch(text)
        if found:
            month = MONTHS.get(found["month"].lower())
            if month is None:
                return None
            return int(found["year"]), month, int(found["day"])
    return None
