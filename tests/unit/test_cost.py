from decimal import Decimal

from app.config import Settings
from app.domain.models import TokenUsage
from app.extraction.client import LLMCall
from app.observability.cost import Prices, cost_usd, total_usage

PEAK = Prices(
    input_cache_hit_per_mtok=Decimal("0.006"),
    input_cache_miss_per_mtok=Decimal("0.3"),
    output_per_mtok=Decimal("1.2"),
)


def call(hit: int, miss: int, output: int) -> LLMCall:
    return LLMCall(
        content="{}",
        usage=TokenUsage(input_cache_hit=hit, input_cache_miss=miss, output=output),
        model_returned="deepseek-flash",
        latency_ms=100,
    )


def test_cost_formula_on_known_numbers() -> None:
    usage = TokenUsage(input_cache_hit=1024, input_cache_miss=476, output=420)

    assert cost_usd(usage, PEAK) == Decimal("0.000653")


def test_one_million_tokens_of_each_kind_cost_the_listed_prices() -> None:
    usage = TokenUsage(input_cache_hit=1_000_000, input_cache_miss=1_000_000, output=1_000_000)

    assert cost_usd(usage, PEAK) == Decimal("1.506000")


def test_quantised_half_up_to_six_places() -> None:
    half_micro = Prices(
        input_cache_hit_per_mtok=Decimal("0"),
        input_cache_miss_per_mtok=Decimal("0.5"),
        output_per_mtok=Decimal("0"),
    )

    assert cost_usd(TokenUsage(input_cache_hit=0, input_cache_miss=1, output=0), half_micro) == (
        Decimal("0.000001")
    )
    assert cost_usd(TokenUsage(input_cache_hit=0, input_cache_miss=0, output=0), PEAK) == (
        Decimal("0.000000")
    )


def test_usage_is_summed_over_both_calls() -> None:
    calls = [call(0, 1400, 420), call(1280, 600, 410)]

    usage = total_usage(calls)

    assert usage == TokenUsage(input_cache_hit=1280, input_cache_miss=2000, output=830)
    assert cost_usd(usage, PEAK) == Decimal("0.001604")


def test_total_usage_of_no_calls_is_zero() -> None:
    assert total_usage([]) == TokenUsage(input_cache_hit=0, input_cache_miss=0, output=0)


def test_prices_from_settings() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://u:p@db:5432/intake",
        llm_model="deepseek-flash",
        llm_price_input_cache_hit_per_mtok=Decimal("0.006"),
        llm_price_input_cache_miss_per_mtok=Decimal("0.3"),
        llm_price_output_per_mtok=Decimal("1.2"),
    )

    assert Prices.from_settings(settings) == PEAK
