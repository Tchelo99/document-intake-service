import hashlib

BOM = "\N{BYTE ORDER MARK}"


class InvalidInput(ValueError):
    """The submitted invoice text cannot be processed (HTTP 422, nothing stored)."""


def clean_text(text: str, max_chars: int) -> str:
    """Text input adapter: BOM and line endings fixed, layout kept for the LLM."""
    text = text.removeprefix(BOM).replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise InvalidInput("Invoice text is empty.")
    if len(text) > max_chars:
        raise InvalidInput(f"Invoice text is longer than {max_chars} characters.")
    return text


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
