import io
from dataclasses import replace
from uuid import UUID

import pytest
from rich.console import Console

from app.config import Settings
from app.domain.models import InvoiceStatus
from app.eval.compare import actual_from_processed, compare_item, summarise
from app.eval.report import UNREACHABLE_WARNING, render_report
from app.eval.runner import EvalOutcome
from app.storage.repository import EvalItem
from tests.unit.test_eval_runner import settings as make_settings
from tests.unit.test_eval_storage import SAMPLES, eval_item
from tests.unit.test_repository import processed


def outcome(items: list[EvalItem], settings: Settings, *, recorded: bool = False) -> EvalOutcome:
    return EvalOutcome(
        run_id=UUID(int=1),
        run_name="deepseek-flash-v1-abc1234-replay",
        mode="replay",
        settings=settings,
        summary=summarise([item.run for item in items]),
        items=items,
        langfuse_status="recorded" if recorded else "unreachable",
        langfuse_run_url="http://localhost:3001/run/1" if recorded else None,
    )


def render(result: EvalOutcome) -> str:
    console = Console(record=True, width=140, file=io.StringIO())
    render_report(console, result)
    return console.export_text()


def perfect_items() -> list[EvalItem]:
    return [eval_item(sample, UUID(int=index)) for index, sample in enumerate(SAMPLES.values())]


def false_accept_item() -> EvalItem:
    item = eval_item(SAMPLES["invoice_04.txt"], UUID(int=4))
    record = processed(status=InvoiceStatus.ACCEPTED, invoice=item.invoice, rejection_reasons=[])
    comparison = compare_item(SAMPLES["invoice_04.txt"], actual_from_processed(record), None, None)
    run = replace(item.run, comparison=comparison)
    return EvalItem(
        run=run, expected=item.expected, status=InvoiceStatus.ACCEPTED, invoice=item.invoice
    )


def test_perfect_run_prints_every_section() -> None:
    text = render(outcome(perfect_items(), make_settings("abc1234")))

    assert "Eval run deepseek-flash-v1-abc1234-replay" in text
    assert "mode replay · model deepseek-flash · prompt v1 · git abc1234" in text
    assert UNREACHABLE_WARNING in text
    for heading in ("Accuracy per field", "Decisions", "Cost and latency"):
        assert heading in text
    assert "line_items" in text
    assert text.count("10/10") >= 9
    assert "Rejection cause match" in text and "3/3" in text
    assert "0.003000 USD" in text
    assert "peak prices, upper bound" in text
    assert "No misses." in text
    assert "✗" not in text


def test_misses_and_false_accepts_are_listed() -> None:
    items = perfect_items()
    items[3] = false_accept_item()

    text = render(outcome(items, make_settings("abc1234")))

    assert "Misses" in text
    assert "invoice_04.txt" in text
    assert "status" in text and "rejected" in text and "accepted" in text
    assert "9/10" in text
    assert "✗" not in text
    assert "No misses." not in text


def test_recorded_run_shows_the_langfuse_link() -> None:
    text = render(outcome(perfect_items(), make_settings("abc1234"), recorded=True))

    assert "Langfuse: recorded" in text
    assert "Langfuse run: http://localhost:3001/run/1" in text
    assert UNREACHABLE_WARNING not in text


def test_no_color_removes_colour_codes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    buffer = io.StringIO()
    console = Console(file=buffer, force_terminal=True, width=140)

    render_report(console, outcome(perfect_items(), make_settings("abc1234")))

    assert "\x1b[32m" not in buffer.getvalue()
    assert "\x1b[33m" not in buffer.getvalue()


def test_colour_is_used_without_no_color(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    buffer = io.StringIO()
    console = Console(file=buffer, force_terminal=True, color_system="standard", width=140)

    render_report(console, outcome(perfect_items(), make_settings("abc1234")))

    assert "\x1b[" in buffer.getvalue()
