from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import pytest

from app.config import Settings
from app.domain.models import FailureCode, InvoiceStatus, ReasonCode, Source, TokenUsage
from app.eval.samples import load_samples
from app.extraction.client import ChatMessage, LLMCall, LLMClientError
from app.extraction.replay import ReplayClient
from app.intake.text import clean_text
from app.observability.tracing import GenerationHandle, SpanHandle, Tracer
from app.pipeline import StepsResult, build_processed, run_steps

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = {sample.file: sample for sample in load_samples(ROOT / "data" / "samples")}
REPLAY = ReplayClient(ROOT / "tests" / "fixtures" / "llm_responses")
USAGE = TokenUsage(input_cache_hit=0, input_cache_miss=1000, output=500)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@db:5432/intake",
        llm_base_url="https://llm.test",
        llm_api_key="sk-test",
        llm_model="deepseek-flash",
        prompt_version="v1",
        llm_price_input_cache_hit_per_mtok="0.006",
        llm_price_input_cache_miss_per_mtok="0.3",
        llm_price_output_per_mtok="1.2",
    )


class RecordingTracer(Tracer):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.spans: list[str] = []
        self.generations: list[tuple[str, Decimal, str | None]] = []

    @contextmanager
    def span(self, name: str, *, input: object | None = None) -> Iterator[SpanHandle]:
        self.spans.append(name)
        yield SpanHandle()

    @contextmanager
    def generation(
        self, name: str, *, model: str, prompt_version: str, input: list[ChatMessage]
    ) -> Iterator[GenerationHandle]:
        yield RecordingGeneration(self.generations, name)


class RecordingGeneration(GenerationHandle):
    def __init__(self, generations: list[tuple[str, Decimal, str | None]], name: str) -> None:
        super().__init__()
        self._generations = generations
        self._name = name

    def record(self, call: LLMCall, cost: Decimal, error: str | None) -> None:
        self._generations.append((self._name, cost, error))


class ScriptedClient:
    def __init__(self, *replies: str | LLMClientError) -> None:
        self._replies = list(replies)

    def complete(self, messages: list[ChatMessage]) -> LLMCall:
        reply = self._replies.pop(0)
        if isinstance(reply, LLMClientError):
            raise reply
        return LLMCall(content=reply, usage=USAGE, model_returned="deepseek-flash", latency_ms=700)


def sample_text(file: str) -> str:
    return clean_text(SAMPLES[file].text, 20000)


def steps_for(file: str, settings: Settings, tracer: Tracer | None = None) -> StepsResult:
    return run_steps(
        sample_text(file), settings=settings, llm=REPLAY, tracer=tracer or Tracer(settings)
    )


def test_accepted_invoice(settings: Settings) -> None:
    steps = steps_for("invoice_01.txt", settings)
    processed = build_processed(
        steps,
        source=Source.API,
        source_name="a.txt",
        settings=settings,
        latency_ms=1500,
        trace_id=None,
    )

    assert processed.status == InvoiceStatus.ACCEPTED
    assert processed.invoice == steps.invoice
    assert processed.rejection_reasons == []
    assert processed.error_code is None
    assert processed.attempts == 1
    assert processed.latency_ms == 1500
    assert processed.llm_latency_ms == steps.calls[0].latency_ms


def test_rejected_invoice_keeps_the_reasons(settings: Settings) -> None:
    processed = build_processed(
        steps_for("invoice_04.txt", settings),
        source=Source.UI,
        source_name=None,
        settings=settings,
        latency_ms=1500,
        trace_id="t-1",
    )

    assert processed.status == InvoiceStatus.REJECTED
    assert [reason.code for reason in processed.rejection_reasons] == [ReasonCode.TOTALS_MISMATCH]
    assert processed.invoice is not None
    assert processed.invoice.total == Decimal("4539.00")
    assert processed.source == Source.UI
    assert processed.trace_id == "t-1"


def test_cost_and_tokens_come_from_the_recorded_usage(settings: Settings) -> None:
    steps = steps_for("invoice_03.txt", settings)
    processed = build_processed(
        steps, source=Source.API, source_name=None, settings=settings, latency_ms=1, trace_id=None
    )

    assert processed.tokens == steps.calls[0].usage
    assert processed.cost_usd == Decimal("0.000324")


def test_extraction_failed_after_repair(settings: Settings) -> None:
    steps = run_steps(
        "INVOICE",
        settings=settings,
        llm=ScriptedClient("not json", "{}"),
        tracer=Tracer(settings),
    )
    processed = build_processed(
        steps, source=Source.API, source_name=None, settings=settings, latency_ms=10, trace_id=None
    )

    assert processed.status == InvoiceStatus.FAILED
    assert processed.invoice is None
    assert processed.error_code == FailureCode.EXTRACTION_FAILED
    assert processed.error_message == (
        "The LLM output did not match the extraction schema after 1 repair retry."
    )
    assert processed.error_details is not None
    assert processed.error_details["attempts"] == 2
    assert processed.attempts == 2
    assert processed.tokens.input_cache_miss == 2000
    assert processed.cost_usd == Decimal("0.001800")
    assert processed.llm_latency_ms == 1400


def test_llm_unavailable(settings: Settings) -> None:
    steps = run_steps(
        "INVOICE",
        settings=settings,
        llm=ScriptedClient(LLMClientError("timeout after 30 s")),
        tracer=Tracer(settings),
    )
    processed = build_processed(
        steps, source=Source.API, source_name=None, settings=settings, latency_ms=10, trace_id=None
    )

    assert processed.status == InvoiceStatus.FAILED
    assert processed.error_code == FailureCode.LLM_UNAVAILABLE
    assert processed.error_details == {"reason": "timeout after 30 s"}
    assert processed.attempts == 0
    assert processed.model_returned is None
    assert processed.cost_usd == Decimal("0.000000")


def test_steps_are_traced(settings: Settings) -> None:
    tracer = RecordingTracer(settings)

    steps_for("invoice_01.txt", settings, tracer)

    assert tracer.spans == ["extract", "normalise", "validate"]
    assert [(name, error) for name, _, error in tracer.generations] == [("extract.call_1", None)]


def test_repair_retry_is_two_generations(settings: Settings) -> None:
    tracer = RecordingTracer(settings)
    valid = REPLAY.complete(
        [
            {"role": "system", "content": ""},
            {"role": "user", "content": sample_text("invoice_01.txt")},
        ]
    ).content

    steps = run_steps("INVOICE", settings=settings, llm=ScriptedClient("", valid), tracer=tracer)

    assert steps.failure is None
    assert [(name, error) for name, _, error in tracer.generations] == [
        ("extract.call_1", "empty response"),
        ("extract.call_2", None),
    ]
    assert tracer.generations[0][1] == Decimal("0.000900")
    assert tracer.spans == ["extract", "normalise", "validate"]
