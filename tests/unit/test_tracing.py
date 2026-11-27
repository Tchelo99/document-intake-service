import json
import logging
import re
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.config import Settings
from app.domain.models import Source
from app.eval.samples import load_samples
from app.extraction.replay import ReplayClient
from app.intake.text import clean_text
from app.observability.logging import JsonFormatter
from app.observability.tracing import Tracer
from app.pipeline import build_processed, log_processed, run_steps

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = next(s for s in load_samples(ROOT / "data" / "samples") if s.file == "invoice_04.txt")
REPLAY = ReplayClient(ROOT / "tests" / "fixtures" / "llm_responses")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@db:5432/intake",
        llm_model="deepseek-flash",
        llm_price_input_cache_hit_per_mtok="0.006",
        llm_price_input_cache_miss_per_mtok="0.3",
        llm_price_output_per_mtok="1.2",
    )


def enabled(settings: Settings) -> Tracer:
    return Tracer(
        settings.model_copy(
            update={
                "langfuse_host": "http://127.0.0.1:9",
                "langfuse_public_key": "pk-test",
                "langfuse_secret_key": SecretStr("sk-test"),
            }
        )
    )


def outcome_with(tracer: Tracer, settings: Settings) -> tuple[str, list[str], str | None]:
    text = clean_text(SAMPLE.text, 20000)
    with tracer.trace("invoice-intake", metadata={"source": "api"}, tags=["source:api"]) as trace:
        steps = run_steps(text, settings=settings, llm=REPLAY, tracer=tracer)
        trace_id = trace.trace_id
    assert steps.outcome is not None
    return steps.outcome.status.value, [r.code for r in steps.outcome.rejection_reasons], trace_id


def test_disabled_tracer_has_no_trace_id(settings: Settings) -> None:
    assert outcome_with(Tracer(settings), settings) == ("rejected", ["totals_mismatch"], None)


def test_enabled_tracer_gives_a_trace_id_and_the_same_result(settings: Settings) -> None:
    status, reasons, trace_id = outcome_with(enabled(settings), settings)

    assert (status, reasons) == ("rejected", ["totals_mismatch"])
    assert trace_id is not None
    assert re.fullmatch(r"[0-9a-f]{32}", trace_id)


def test_sdk_errors_never_change_the_result(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    tracer = enabled(settings)
    assert tracer.client is not None

    def broken(**kwargs: object) -> None:
        raise RuntimeError("sdk down")

    monkeypatch.setattr(tracer.client, "start_as_current_observation", broken)

    with caplog.at_level(logging.WARNING):
        assert outcome_with(tracer, settings) == ("rejected", ["totals_mismatch"], None)
    assert any(record.getMessage() == "langfuse_error" for record in caplog.records)


def test_flush_errors_are_swallowed(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    tracer = enabled(settings)
    assert tracer.client is not None

    def broken() -> None:
        raise RuntimeError("export failed")

    monkeypatch.setattr(tracer.client, "flush", broken)

    tracer.flush()


def test_errors_inside_the_trace_still_propagate(settings: Settings) -> None:
    tracer = enabled(settings)

    with (
        pytest.raises(ValueError, match="bad input"),
        tracer.trace("invoice-intake", metadata={}, tags=[]),
    ):
        raise ValueError("bad input")


def test_invoice_processed_log_has_no_invoice_text(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    steps = run_steps(
        clean_text(SAMPLE.text, 20000), settings=settings, llm=REPLAY, tracer=Tracer(settings)
    )
    processed = build_processed(
        steps, source=Source.API, source_name=None, settings=settings, latency_ms=5, trace_id=None
    )

    with caplog.at_level(logging.INFO):
        log_processed(processed)

    record = next(r for r in caplog.records if r.getMessage() == "invoice_processed")
    line = json.loads(JsonFormatter().format(record))
    assert line["event"] == "invoice_processed"
    assert line["level"] == "INFO"
    assert line["status"] == "rejected"
    assert line["invoice_id"] == str(processed.id)
    assert line["tokens"]["output"] > 0
    assert line["error_code"] is None
    assert "ts" in line
    assert SAMPLE.text[:30] not in json.dumps(line)
    assert "supplier_name" not in json.dumps(line)
