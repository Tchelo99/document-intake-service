import json
from dataclasses import dataclass
from decimal import Decimal

from pydantic import ValidationError

from app.domain.models import RawExtraction
from app.extraction.client import ChatMessage, LLMCall, LLMClient, LLMClientError
from app.extraction.prompt import build_messages, build_repair_messages

MAX_ERROR_CHARS = 500


@dataclass(frozen=True)
class ExtractionResult:
    raw: RawExtraction
    calls: list[LLMCall]
    """1, or 2 when the repair retry was used."""


class SchemaError(Exception):
    """The LLM output is blank, not json, or does not match RawExtraction."""


class ExtractionFailed(Exception):
    def __init__(self, calls: list[LLMCall], last_error: str) -> None:
        super().__init__(last_error)
        self.calls = calls
        self.last_error = last_error


class LLMUnavailable(Exception):
    def __init__(self, calls: list[LLMCall], reason: str) -> None:
        super().__init__(reason)
        self.calls = calls
        """Calls completed before the failure (0 or 1)."""
        self.reason = reason


def parse_raw_extraction(content: str) -> RawExtraction:
    if not content.strip():
        raise SchemaError("empty response")
    try:
        payload = json.loads(content, parse_float=Decimal)
    except json.JSONDecodeError as error:
        raise SchemaError(f"not valid json: {error.msg}") from error
    try:
        return RawExtraction.model_validate(payload)
    except ValidationError as error:
        raise SchemaError(_format_validation_error(error)) from error


def _format_validation_error(error: ValidationError) -> str:
    parts = [
        f"{'.'.join(str(part) for part in detail['loc']) or '(root)'}: {detail['msg']}"
        for detail in error.errors()
    ]
    return "; ".join(parts)[:MAX_ERROR_CHARS]


def extract(invoice_text: str, client: LLMClient, system_prompt: str) -> ExtractionResult:
    """One call, then exactly one repair retry carrying the validation error."""
    messages = build_messages(system_prompt, invoice_text)
    calls: list[LLMCall] = []

    first = _call(client, messages, calls)
    try:
        return ExtractionResult(raw=parse_raw_extraction(first.content), calls=calls)
    except SchemaError as error:
        repair_messages = build_repair_messages(messages, first.content, str(error))

    second = _call(client, repair_messages, calls)
    try:
        return ExtractionResult(raw=parse_raw_extraction(second.content), calls=calls)
    except SchemaError as error:
        raise ExtractionFailed(calls, str(error)) from error


def _call(client: LLMClient, messages: list[ChatMessage], calls: list[LLMCall]) -> LLMCall:
    try:
        call = client.complete(messages)
    except LLMClientError as error:
        raise LLMUnavailable(list(calls), error.reason) from error
    calls.append(call)
    return call
