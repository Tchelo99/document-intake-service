import json
from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from app.domain.models import (
    DateStatus,
    InvoiceStatus,
    Issue,
    NormalisedInvoice,
    ProcessedInvoice,
    RawExtraction,
    ReasonCode,
    WarningCode,
)


def raw_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "supplier_name": "Acme Supplies",
        "invoice_number": "INV-1",
        "date_raw": "03/11/2026",
        "currency_raw": "US$",
        "total": "1068.00",
        "tax_amount": "68.00",
        "line_items": [
            {"description": "Widget", "quantity": "2", "unit_price": "500.00", "amount": "1000.00"}
        ],
    }
    payload.update(overrides)
    return payload


def parse_llm_content(content: str) -> RawExtraction:
    return RawExtraction.model_validate(json.loads(content, parse_float=Decimal))


def test_decimal_strings_and_json_numbers_become_decimals() -> None:
    content = json.dumps(raw_payload(total="1068.00", tax_amount=None)).replace(
        '"1068.00"', "1068.10"
    )

    extraction = parse_llm_content(content)

    assert extraction.total == Decimal("1068.10")
    assert extraction.tax_amount is None
    assert extraction.line_items[0].amount == Decimal("1000.00")


@pytest.mark.parametrize("written", ["1,068.00", "14 500,00", "abc"])
def test_number_still_in_written_format_is_rejected(written: str) -> None:
    with pytest.raises(ValidationError):
        RawExtraction.model_validate(raw_payload(total=written))


def test_unknown_field_from_the_llm_is_rejected() -> None:
    with pytest.raises(ValidationError):
        RawExtraction.model_validate(raw_payload(invoice_date="2026-11-03"))


def test_unknown_line_item_field_is_rejected() -> None:
    line = {"description": "x", "quantity": None, "unit_price": None, "amount": "1", "vat": "0"}

    with pytest.raises(ValidationError):
        RawExtraction.model_validate(raw_payload(line_items=[line]))


def test_missing_key_is_rejected() -> None:
    payload = raw_payload()
    del payload["invoice_number"]

    with pytest.raises(ValidationError):
        RawExtraction.model_validate(payload)


@pytest.mark.parametrize("model", [RawExtraction, NormalisedInvoice, ProcessedInvoice, Issue])
def test_models_are_frozen(model: type[BaseModel]) -> None:
    assert model.model_config.get("frozen") is True


def test_enum_values_match_the_contract() -> None:
    assert [s.value for s in InvoiceStatus] == ["accepted", "rejected", "failed"]
    assert [c.value for c in ReasonCode] == [
        "missing_field",
        "invoice_date_invalid",
        "totals_mismatch",
    ]
    assert [c.value for c in WarningCode] == ["line_arithmetic", "tax_missing", "precision_lost"]
    assert [s.value for s in DateStatus] == ["ok", "missing", "invalid"]


def test_issue_serialises_codes_as_plain_strings() -> None:
    issue = Issue(code=ReasonCode.TOTALS_MISMATCH, field="total", message="Totals do not add up")

    assert issue.model_dump(mode="json") == {
        "code": "totals_mismatch",
        "field": "total",
        "message": "Totals do not add up",
    }
