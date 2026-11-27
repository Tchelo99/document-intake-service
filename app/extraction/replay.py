import hashlib
import json
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.domain.models import TokenUsage
from app.extraction.client import ChatMessage, LLMCall, LLMClientError

LLM_RESPONSES_DIR = Path("tests/fixtures/llm_responses")


class RecordedCall(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    content: str
    usage: TokenUsage
    model_returned: str | None
    latency_ms: int

    @classmethod
    def from_call(cls, call: LLMCall) -> "RecordedCall":
        return cls(
            content=call.content,
            usage=call.usage,
            model_returned=call.model_returned,
            latency_ms=call.latency_ms,
        )

    def to_call(self) -> LLMCall:
        return LLMCall(
            content=self.content,
            usage=self.usage,
            model_returned=self.model_returned,
            latency_ms=self.latency_ms,
        )


class RecordedResponse(BaseModel):
    """One file in tests/fixtures/llm_responses/: every LLM call made for one invoice."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    file: str
    text_sha256: str
    model: str
    prompt_version: str
    recorded_at: datetime
    calls: list[RecordedCall]


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ReplayClient:
    """LLMClient that answers from recorded responses, keyed by the invoice text hash."""

    def __init__(self, fixtures_dir: Path = LLM_RESPONSES_DIR) -> None:
        self._responses: dict[str, RecordedResponse] = {}
        for path in sorted(fixtures_dir.glob("invoice_*.json")):
            response = RecordedResponse.model_validate(json.loads(path.read_text(encoding="utf-8")))
            self._responses[response.text_sha256] = response

    def complete(self, messages: list[ChatMessage]) -> LLMCall:
        invoice_text = next(m["content"] for m in messages if m["role"] == "user")
        response = self._responses.get(text_sha256(invoice_text))
        call_index = sum(1 for m in messages if m["role"] == "assistant")
        if response is None or call_index >= len(response.calls):
            raise LLMClientError("no recorded response")
        return response.calls[call_index].to_call()
