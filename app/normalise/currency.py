CURRENCY_MAP: dict[str, str] = {
    "SAR": "SAR",
    "SR": "SAR",
    "ر.س": "SAR",
    "USD": "USD",
    "$": "USD",
    "US$": "USD",
    "EUR": "EUR",
    "€": "EUR",
    "DZD": "DZD",
    "DA": "DZD",
    "دج": "DZD",
}


def map_currency(currency_raw: str | None) -> str | None:
    """Map a currency as written to its ISO 4217 code (N-7); unknown or missing gives None."""
    if currency_raw is None:
        return None
    return CURRENCY_MAP.get(currency_raw.strip().upper())
