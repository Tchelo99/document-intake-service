from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from app.config import Settings
from app.domain.models import TokenUsage

MICRO_USD = Decimal("0.000001")
TOKENS_PER_PRICE_UNIT = 1_000_000


@dataclass(frozen=True)
class Prices:
    """USD per 1M tokens, peak rates (D-008), so the cost is an upper bound."""

    input_cache_hit_per_mtok: Decimal
    input_cache_miss_per_mtok: Decimal
    output_per_mtok: Decimal

    @classmethod
    def from_settings(cls, settings: Settings) -> "Prices":
        return cls(
            input_cache_hit_per_mtok=settings.llm_price_input_cache_hit_per_mtok,
            input_cache_miss_per_mtok=settings.llm_price_input_cache_miss_per_mtok,
            output_per_mtok=settings.llm_price_output_per_mtok,
        )


class HasUsage(Protocol):
    @property
    def usage(self) -> TokenUsage: ...


def cost_usd(usage: TokenUsage, prices: Prices) -> Decimal:
    total = (
        usage.input_cache_hit * prices.input_cache_hit_per_mtok
        + usage.input_cache_miss * prices.input_cache_miss_per_mtok
        + usage.output * prices.output_per_mtok
    ) / TOKENS_PER_PRICE_UNIT
    return total.quantize(MICRO_USD, rounding=ROUND_HALF_UP)


def total_usage(calls: Sequence[HasUsage]) -> TokenUsage:
    return TokenUsage(
        input_cache_hit=sum(call.usage.input_cache_hit for call in calls),
        input_cache_miss=sum(call.usage.input_cache_miss for call in calls),
        output=sum(call.usage.output for call in calls),
    )
