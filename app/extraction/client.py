import time
from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict

import httpx2
import openai
from openai.types.chat import (
    ChatCompletionAssistantMessageParam,
    ChatCompletionMessageParam,
    ChatCompletionSystemMessageParam,
    ChatCompletionUserMessageParam,
)
from openai.types.completion_usage import CompletionUsage

from app.config import Settings
from app.domain.models import TokenUsage

NON_THINKING = {"thinking": {"type": "disabled"}}


class ChatMessage(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMCall:
    content: str
    usage: TokenUsage
    model_returned: str | None
    latency_ms: int


class LLMClientError(Exception):
    """Transport-level failure that survived the SDK's own retries."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LLMClient(Protocol):
    def complete(self, messages: list[ChatMessage]) -> LLMCall: ...


class DeepSeekClient:
    """DeepSeek chat completions through the openai SDK: JSON mode, thinking off (D-007)."""

    def __init__(
        self,
        settings: Settings,
        *,
        max_retries: int = openai.DEFAULT_MAX_RETRIES,
        http_client: httpx2.Client | None = None,
    ) -> None:
        self._settings = settings
        api_key = settings.llm_api_key.get_secret_value()
        self._client = (
            openai.OpenAI(
                base_url=settings.llm_base_url,
                api_key=api_key,
                timeout=settings.llm_timeout_seconds,
                max_retries=max_retries,
                http_client=http_client,
            )
            if api_key
            else None
        )

    def complete(self, messages: list[ChatMessage]) -> LLMCall:
        if self._client is None:
            raise LLMClientError("LLM_API_KEY is not set")
        started = time.perf_counter()
        try:
            response = self._client.chat.completions.create(
                model=self._settings.llm_model,
                messages=[_to_openai(message) for message in messages],
                response_format={"type": "json_object"},
                max_tokens=self._settings.llm_max_tokens,
                temperature=0,
                extra_body=NON_THINKING,
            )
        except openai.APITimeoutError as error:
            reason = f"timeout after {self._settings.llm_timeout_seconds:g} s"
            raise LLMClientError(reason) from error
        except openai.APIConnectionError as error:
            raise LLMClientError("connection error") from error
        except openai.APIStatusError as error:
            raise LLMClientError(f"HTTP {error.status_code}") from error
        latency_ms = round((time.perf_counter() - started) * 1000)

        content = response.choices[0].message.content if response.choices else None
        return LLMCall(
            content=content or "",
            usage=_token_usage(response.usage),
            model_returned=response.model or None,
            latency_ms=latency_ms,
        )


def _to_openai(message: ChatMessage) -> ChatCompletionMessageParam:
    match message["role"]:
        case "system":
            return ChatCompletionSystemMessageParam(role="system", content=message["content"])
        case "user":
            return ChatCompletionUserMessageParam(role="user", content=message["content"])
        case "assistant":
            return ChatCompletionAssistantMessageParam(role="assistant", content=message["content"])


def _token_usage(usage: CompletionUsage | None) -> TokenUsage:
    """DeepSeek reports cache hits and misses as extra usage fields; missing counts are 0."""
    if usage is None:
        return TokenUsage(input_cache_hit=0, input_cache_miss=0, output=0)
    extra = usage.model_extra or {}
    return TokenUsage(
        input_cache_hit=_count(extra.get("prompt_cache_hit_tokens")),
        input_cache_miss=_count(extra.get("prompt_cache_miss_tokens")),
        output=_count(usage.completion_tokens),
    )


def _count(value: object) -> int:
    return value if isinstance(value, int) else 0
