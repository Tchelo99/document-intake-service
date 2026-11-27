import pytest

from app.intake.text import BOM, InvalidInput, clean_text, text_sha256


def test_leading_bom_is_removed() -> None:
    assert clean_text(f"{BOM}INVOICE\n", 100) == "INVOICE\n"


def test_line_endings_become_newlines() -> None:
    assert clean_text("a\r\nb\rc\n", 100) == "a\nb\nc\n"


def test_layout_is_kept() -> None:
    text = "  Description      Qty\n  Paper             12\n\n"

    assert clean_text(text, 100) == text


@pytest.mark.parametrize("text", ["", "   ", "\n\t\r\n", f"{BOM} "])
def test_empty_or_whitespace_only_is_invalid(text: str) -> None:
    with pytest.raises(InvalidInput, match=r"^Invoice text is empty\.$"):
        clean_text(text, 100)


def test_too_long_is_invalid() -> None:
    with pytest.raises(InvalidInput, match=r"^Invoice text is longer than 10 characters\.$"):
        clean_text("x" * 11, 10)


def test_limit_is_inclusive() -> None:
    assert clean_text("x" * 10, 10) == "x" * 10


def test_text_sha256_is_hex_of_utf8() -> None:
    assert text_sha256("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
