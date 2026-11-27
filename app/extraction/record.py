"""Record one live extraction per sample into tests/fixtures/llm_responses/.

Run with the live settings: python -m app.extraction.record. Each run calls the paid LLM API
once or twice per sample and overwrites the fixtures.
"""

from datetime import UTC, datetime
from pathlib import Path

from rich.console import Console

from app.config import Settings, get_settings
from app.eval.samples import load_samples
from app.extraction.client import ChatMessage, DeepSeekClient, LLMCall, LLMClient
from app.extraction.extract import ExtractionFailed, LLMUnavailable, extract
from app.extraction.prompt import load_prompt
from app.extraction.replay import LLM_RESPONSES_DIR, RecordedCall, RecordedResponse, text_sha256
from app.intake.text import clean_text


class RecordingClient:
    def __init__(self, inner: LLMClient) -> None:
        self._inner = inner
        self.calls: list[LLMCall] = []

    def complete(self, messages: list[ChatMessage]) -> LLMCall:
        call = self._inner.complete(messages)
        self.calls.append(call)
        return call


def record(settings: Settings, out_dir: Path = LLM_RESPONSES_DIR) -> list[str]:
    """Return one status line per sample."""
    system_prompt = load_prompt(settings.prompt_version)
    live = DeepSeekClient(settings)
    lines = []
    for sample in load_samples():
        text = clean_text(sample.text, settings.max_invoice_chars)
        client = RecordingClient(live)
        try:
            extract(text, client, system_prompt)
            outcome = "ok"
        except ExtractionFailed as error:
            outcome = f"extraction failed: {error.last_error}"
        except LLMUnavailable as error:
            lines.append(f"{sample.file}: llm unavailable ({error.reason}), not recorded")
            continue
        response = RecordedResponse(
            file=sample.file,
            text_sha256=text_sha256(text),
            model=settings.llm_model,
            prompt_version=settings.prompt_version,
            recorded_at=datetime.now(UTC).replace(microsecond=0),
            calls=[RecordedCall.from_call(call) for call in client.calls],
        )
        target = out_dir / sample.file.replace(".txt", ".json")
        target.write_text(response.model_dump_json(indent=2) + "\n", encoding="utf-8")
        lines.append(f"{sample.file}: {outcome}, {len(client.calls)} call(s)")
    return lines


if __name__ == "__main__":
    console = Console()
    for line in record(get_settings()):
        console.print(line, markup=False)
