from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.models import TokenUsage
from app.eval.samples import load_samples
from app.extraction.client import LLMClientError
from app.extraction.extract import parse_raw_extraction
from app.extraction.prompt import build_messages, build_repair_messages
from app.extraction.replay import RecordedCall, RecordedResponse, ReplayClient, text_sha256
from app.intake.text import clean_text

INVOICE = "INVOICE\nTotal: 10.00\n"


def recorded_call(content: str) -> RecordedCall:
    return RecordedCall(
        content=content,
        usage=TokenUsage(input_cache_hit=0, input_cache_miss=100, output=40),
        model_returned="deepseek-flash",
        latency_ms=900,
    )


@pytest.fixture
def fixtures_dir(tmp_path: Path) -> Path:
    response = RecordedResponse(
        file="invoice_01.txt",
        text_sha256=text_sha256(INVOICE),
        model="deepseek-flash",
        prompt_version="v1",
        recorded_at=datetime(2026, 11, 27, 11, 2, tzinfo=UTC),
        calls=[recorded_call("first"), recorded_call("second")],
    )
    (tmp_path / "invoice_01.json").write_text(response.model_dump_json(), encoding="utf-8")
    return tmp_path


def test_first_call_is_found_by_text_hash(fixtures_dir: Path) -> None:
    call = ReplayClient(fixtures_dir).complete(build_messages("any prompt", INVOICE))

    assert call.content == "first"
    assert call.usage.input_cache_miss == 100
    assert call.latency_ms == 900


def test_repair_call_returns_the_second_recording(fixtures_dir: Path) -> None:
    repair = build_repair_messages(build_messages("any prompt", INVOICE), "first", "error")

    assert ReplayClient(fixtures_dir).complete(repair).content == "second"


def test_unknown_text_has_no_recording(fixtures_dir: Path) -> None:
    with pytest.raises(LLMClientError, match="no recorded response"):
        ReplayClient(fixtures_dir).complete(build_messages("any prompt", "other text"))


def test_third_call_has_no_recording(fixtures_dir: Path) -> None:
    messages = build_messages("any prompt", INVOICE)
    messages += [{"role": "assistant", "content": "a"}, {"role": "assistant", "content": "b"}]

    with pytest.raises(LLMClientError, match="no recorded response"):
        ReplayClient(fixtures_dir).complete(messages)


def test_text_sha256_is_hex_of_utf8() -> None:
    assert text_sha256("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


ROOT = Path(__file__).resolve().parents[2]


def test_recorded_fixtures_answer_every_cleaned_sample() -> None:
    client = ReplayClient(ROOT / "tests" / "fixtures" / "llm_responses")

    for sample in load_samples(ROOT / "data" / "samples"):
        text = clean_text(sample.text, 20000)
        call = client.complete(build_messages("any prompt", text))

        parse_raw_extraction(call.content)
