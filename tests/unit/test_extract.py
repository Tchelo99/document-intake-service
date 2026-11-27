import json
from decimal import Decimal

import pytest

from app.domain.models import TokenUsage
from app.extraction.client import ChatMessage, LLMCall, LLMClientError
from app.extraction.extract import (
    ExtractionFailed,
    LLMUnavailable,
    SchemaError,
    extract,
    parse_raw_extraction,
)

VALID = json.dumps(
    {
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
)


class ScriptedClient:
    """Returns the scripted replies in order; an exception in the script is raised instead."""

    def __init__(self, *replies: str | LLMClientError) -> None:
        self._replies = list(replies)
        self.received: list[list[ChatMessage]] = []

    def complete(self, messages: list[ChatMessage]) -> LLMCall:
        self.received.append(messages)
        reply = self._replies.pop(0)
        if isinstance(reply, LLMClientError):
            raise reply
        return LLMCall(
            content=reply,
            usage=TokenUsage(input_cache_hit=0, input_cache_miss=100, output=50),
            model_returned="deepseek-flash",
            latency_ms=10,
        )


def test_valid_first_call() -> None:
    client = ScriptedClient(VALID)

    result = extract("invoice text", client, "system prompt")

    assert result.raw.total == Decimal("1068.00")
    assert len(result.calls) == 1
    assert client.received[0] == [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "invoice text"},
    ]


def test_invalid_then_repaired() -> None:
    client = ScriptedClient('{"total": "1,068.00"}', VALID)

    result = extract("invoice text", client, "system prompt")

    assert len(result.calls) == 2
    repair = client.received[1]
    assert repair[2] == {"role": "assistant", "content": '{"total": "1,068.00"}'}
    assert repair[3]["role"] == "user"
    assert "supplier_name: Field required" in repair[3]["content"]
    assert "total:" in repair[3]["content"]


def test_blank_content_goes_to_repair() -> None:
    client = ScriptedClient("   \n", VALID)

    result = extract("invoice text", client, "system prompt")

    assert len(result.calls) == 2
    assert "empty response" in client.received[1][3]["content"]


def test_invalid_twice_fails_after_one_retry() -> None:
    client = ScriptedClient("not json", "{}")

    with pytest.raises(ExtractionFailed) as raised:
        extract("invoice text", client, "system prompt")

    assert len(raised.value.calls) == 2
    assert [call.content for call in raised.value.calls] == ["not json", "{}"]
    assert "supplier_name: Field required" in raised.value.last_error
    assert len(client.received) == 2


def test_client_error_on_first_call_is_unavailable() -> None:
    client = ScriptedClient(LLMClientError("timeout after 30 s"))

    with pytest.raises(LLMUnavailable) as raised:
        extract("invoice text", client, "system prompt")

    assert raised.value.reason == "timeout after 30 s"
    assert raised.value.calls == []


def test_client_error_on_repair_call_keeps_the_first_call() -> None:
    client = ScriptedClient("not json", LLMClientError("HTTP 503"))

    with pytest.raises(LLMUnavailable) as raised:
        extract("invoice text", client, "system prompt")

    assert raised.value.reason == "HTTP 503"
    assert [call.content for call in raised.value.calls] == ["not json"]


def test_extra_key_is_rejected() -> None:
    payload = json.loads(VALID)
    payload["invoice_date"] = "2026-11-03"

    with pytest.raises(SchemaError, match="invoice_date: Extra inputs are not permitted"):
        parse_raw_extraction(json.dumps(payload))


def test_not_json_message() -> None:
    with pytest.raises(SchemaError, match=r"^not valid json: Expecting value$"):
        parse_raw_extraction("total: 12")


def test_error_message_is_capped() -> None:
    lines = [{"description": "x", "quantity": "a", "unit_price": "b", "amount": "c"}] * 50
    payload = json.loads(VALID)
    payload["line_items"] = lines

    with pytest.raises(SchemaError) as raised:
        parse_raw_extraction(json.dumps(payload))

    assert len(str(raised.value)) == 500
    assert str(raised.value).startswith("line_items.0.quantity:")
