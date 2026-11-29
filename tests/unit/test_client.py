import json
from collections.abc import Callable, Mapping

import httpx2
import pytest
from pydantic import SecretStr

from app.config import Settings
from app.domain.models import TokenUsage
from app.extraction.client import DeepSeekClient, LLMClientError
from app.extraction.prompt import build_messages

Handler = Callable[[httpx2.Request], httpx2.Response]


def settings() -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@db:5432/intake",
        llm_base_url="https://llm.test",
        llm_api_key="sk-test",
        llm_model="deepseek-flash",
        llm_timeout_seconds=30,
        llm_max_tokens=2000,
        llm_price_input_cache_hit_per_mtok="0.006",
        llm_price_input_cache_miss_per_mtok="0.3",
        llm_price_output_per_mtok="1.2",
    )


def client_with(handler: Handler) -> DeepSeekClient:
    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return DeepSeekClient(settings(), max_retries=0, http_client=http_client)


def completion(content: str | None, usage: Mapping[str, int] | None = None) -> httpx2.Response:
    body: dict[str, object] = {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 1764200000,
        "model": "deepseek-flash",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
    }
    if usage is not None:
        body["usage"] = dict(usage)
    return httpx2.Response(200, json=body)


USAGE = {
    "prompt_tokens": 1500,
    "completion_tokens": 420,
    "total_tokens": 1920,
    "prompt_cache_hit_tokens": 1024,
    "prompt_cache_miss_tokens": 476,
}


def test_request_uses_json_mode_non_thinking_and_fixed_settings() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return completion('{"total": "1.00"}', USAGE)

    client_with(handler).complete(build_messages("system text", "invoice text"))

    [request] = requests
    body = json.loads(request.content)
    assert str(request.url) == "https://llm.test/chat/completions"
    assert request.headers["authorization"] == "Bearer sk-test"
    assert body["model"] == "deepseek-flash"
    assert body["messages"] == [
        {"role": "system", "content": "system text"},
        {"role": "user", "content": "invoice text"},
    ]
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert body["temperature"] == 0
    assert body["max_tokens"] == 2000
    assert "top_p" not in body


def test_response_content_usage_and_model() -> None:
    call = client_with(lambda _: completion('{"total": "1.00"}', USAGE)).complete(
        build_messages("s", "u")
    )

    assert call.content == '{"total": "1.00"}'
    assert call.usage == TokenUsage(input_cache_hit=1024, input_cache_miss=476, output=420)
    assert call.model_returned == "deepseek-flash"
    assert call.latency_ms >= 0


def test_missing_usage_and_content_become_zero_and_empty() -> None:
    call = client_with(lambda _: completion(None)).complete(build_messages("s", "u"))

    assert call.content == ""
    assert call.usage == TokenUsage(input_cache_hit=0, input_cache_miss=0, output=0)


def test_usage_without_cache_fields_counts_zero_cache_tokens() -> None:
    usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}

    call = client_with(lambda _: completion("{}", usage)).complete(build_messages("s", "u"))

    assert call.usage == TokenUsage(input_cache_hit=0, input_cache_miss=0, output=5)


def test_http_error_status_becomes_client_error() -> None:
    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503, json={"error": {"message": "busy"}})

    with pytest.raises(LLMClientError) as raised:
        client_with(handler).complete(build_messages("s", "u"))

    assert raised.value.reason == "HTTP 503"


def test_timeout_becomes_client_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("timed out", request=request)

    with pytest.raises(LLMClientError) as raised:
        client_with(handler).complete(build_messages("s", "u"))

    assert raised.value.reason == "timeout after 30 s"


def test_missing_api_key_becomes_client_error_without_a_request() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("no request may be sent without an API key")

    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    client = DeepSeekClient(
        settings().model_copy(update={"llm_api_key": SecretStr("")}),
        max_retries=0,
        http_client=http_client,
    )

    with pytest.raises(LLMClientError) as raised:
        client.complete(build_messages("s", "u"))

    assert raised.value.reason == "LLM_API_KEY is not set"


def test_connection_error_becomes_client_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    with pytest.raises(LLMClientError) as raised:
        client_with(handler).complete(build_messages("s", "u"))

    assert raised.value.reason == "connection error"
