import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.models import RawExtraction
from app.extraction.client import ChatMessage
from app.extraction.prompt import build_messages, build_repair_messages, load_prompt

SAMPLE_INVOICES = Path(__file__).resolve().parents[2] / "data" / "samples" / "invoices"
PROMPT = load_prompt("v1")


def example_output(prompt: str) -> RawExtraction:
    block = re.search(r"```json\n(.*?)\n```", prompt, re.DOTALL)
    assert block is not None
    return RawExtraction.model_validate(json.loads(block.group(1), parse_float=Decimal))


def test_prompt_mentions_json_for_deepseek_json_mode() -> None:
    assert "json" in PROMPT
    assert PROMPT.rstrip().endswith("Return only the json object.")


def test_prompt_names_every_raw_extraction_field() -> None:
    fields = set(RawExtraction.model_fields) | {"description", "quantity", "unit_price", "amount"}

    for field in fields:
        assert f"`{field}`" in PROMPT


def test_example_output_matches_the_schema() -> None:
    example = example_output(PROMPT)

    assert example.date_raw == "07.09.2026"
    assert example.total == Decimal("2671.55")
    assert example.line_items[-1].amount == Decimal("-100.00")


def test_example_invoice_is_not_a_sample() -> None:
    supplier = example_output(PROMPT).supplier_name
    assert supplier is not None

    for sample in SAMPLE_INVOICES.glob("*.txt"):
        assert supplier not in sample.read_text(encoding="utf-8")


def test_unknown_version_raises() -> None:
    with pytest.raises(FileNotFoundError):
        load_prompt("v999")


def test_build_messages() -> None:
    assert build_messages("system text", "invoice text") == [
        {"role": "system", "content": "system text"},
        {"role": "user", "content": "invoice text"},
    ]


def test_repair_messages_carry_the_bad_output_and_the_error() -> None:
    first: list[ChatMessage] = build_messages("system text", "invoice text")

    repair = build_repair_messages(first, '{"total": 12,5}', "not valid json: Expecting ','")

    assert repair[:2] == first
    assert repair[2] == {"role": "assistant", "content": '{"total": 12,5}'}
    assert repair[3]["role"] == "user"
    assert repair[3]["content"] == (
        "Your previous answer was not valid for the required json shape: "
        "not valid json: Expecting ','. Return the corrected json object only. "
        "The same rules apply: copy values as written, never calculate or fill in missing values."
    )
