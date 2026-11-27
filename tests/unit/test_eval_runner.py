from app.config import Settings
from app.domain.models import TokenUsage
from app.eval.runner import final_raw, run_name, schema_failures
from app.extraction.client import LLMCall

VALID = (
    '{"supplier_name": "A", "invoice_number": "1", "date_raw": "2026-10-05", '
    '"currency_raw": "USD", "total": "10.00", "tax_amount": "0.00", "line_items": []}'
)


def call(content: str) -> LLMCall:
    return LLMCall(
        content=content,
        usage=TokenUsage(input_cache_hit=0, input_cache_miss=1, output=1),
        model_returned=None,
        latency_ms=1,
    )


def settings(git_sha: str) -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@db:5432/intake",
        llm_model="deepseek-flash",
        prompt_version="v1",
        git_sha=git_sha,
        llm_price_input_cache_hit_per_mtok="0.006",
        llm_price_input_cache_miss_per_mtok="0.3",
        llm_price_output_per_mtok="1.2",
    )


def test_run_name_is_model_prompt_and_sha() -> None:
    assert run_name(settings("abc1234"), replay=False) == "deepseek-flash-v1-abc1234"
    assert run_name(settings("abc1234"), replay=True) == "deepseek-flash-v1-abc1234-replay"


def test_final_raw_is_the_last_call() -> None:
    raw = final_raw([call("not json"), call(VALID)])

    assert raw is not None
    assert raw.supplier_name == "A"


def test_final_raw_is_none_without_a_valid_last_call() -> None:
    assert final_raw([]) is None
    assert final_raw([call(VALID), call("{}")]) is None


def test_schema_failures_count_calls_that_did_not_parse() -> None:
    assert schema_failures([call(VALID)]) == 0
    assert schema_failures([call(""), call(VALID)]) == 1
    assert schema_failures([call("x"), call("{}")]) == 2
