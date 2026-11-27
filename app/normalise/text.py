def normalise_text(value: str | None) -> str | None:
    """Trim and collapse internal whitespace (N-1); an empty result becomes None."""
    if value is None:
        return None
    collapsed = " ".join(value.split())
    return collapsed or None
