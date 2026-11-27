from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from fastapi.testclient import TestClient

from app.config import Settings
from app.dependencies import get_session
from app.domain.models import InvoiceStatus
from app.eval.compare import actual_from_processed, compare_item, summarise
from app.storage.repository import EvalItem, EvalRunView, apply_summary, eval_result_row
from app.storage.tables import EvalRunRow
from app.web.routes import field_bars
from tests.unit.test_api import make_app
from tests.unit.test_api import settings as api_settings
from tests.unit.test_eval_storage import SAMPLES, eval_item
from tests.unit.test_repository import processed

settings = api_settings


def run_row(items: list[EvalItem], *, recorded: bool) -> EvalRunRow:
    row = EvalRunRow(
        id=UUID(int=1),
        run_name="deepseek-flash-v1-abc1234",
        started_at=datetime(2026, 11, 27, 14, 0, tzinfo=UTC),
        finished_at=datetime(2026, 11, 27, 14, 1, tzinfo=UTC),
        mode="live",
        model="deepseek-flash",
        prompt_version="v1",
        git_sha="abc1234",
        dataset_name="invoice-samples-v0.1",
        langfuse_status="recorded" if recorded else "unreachable",
        langfuse_run_url="http://localhost:3001/project/p/datasets/d/runs/r" if recorded else None,
    )
    apply_summary(row, summarise([item.run for item in items]))
    row.results = [eval_result_row(item) for item in items]
    return row


def run_view(items: list[EvalItem], *, recorded: bool) -> EvalRunView:
    return EvalRunView.model_validate(run_row(items, recorded=recorded), from_attributes=True)


class RunSession:
    def __init__(self, row: EvalRunRow) -> None:
        self._row = row

    def scalar(self, query: object) -> EvalRunRow:
        return self._row


def perfect_items() -> list[EvalItem]:
    return [eval_item(sample, UUID(int=i)) for i, sample in enumerate(SAMPLES.values())]


def with_false_accept(items: list[EvalItem]) -> list[EvalItem]:
    item = items[3]
    record = processed(status=InvoiceStatus.ACCEPTED, invoice=item.invoice, rejection_reasons=[])
    comparison = compare_item(SAMPLES["invoice_04.txt"], actual_from_processed(record), None, None)
    items[3] = replace(
        item, run=replace(item.run, comparison=comparison), status=InvoiceStatus.ACCEPTED
    )
    return items


def render(row: EvalRunRow, settings: Settings) -> str:
    app = make_app(settings)

    def session() -> Iterator[RunSession]:
        yield RunSession(row)

    app.dependency_overrides[get_session] = session
    response = TestClient(app).get("/evaluation")
    assert response.status_code == 200
    return response.text


def test_empty_state(settings: Settings) -> None:
    response = TestClient(make_app(settings)).get("/evaluation")

    assert response.status_code == 200
    assert "No evaluation run yet." in response.text
    assert "make eval" in response.text


def test_perfect_run_shows_bars_counters_and_link(settings: Settings) -> None:
    html = render(run_row(perfect_items(), recorded=True), settings)

    assert "deepseek-flash-v1-abc1234" in html
    assert 'role="img" aria-label="total: 10 of 10"' in html
    assert "10/10 (100%)" in html
    assert html.count('role="img"') == 8
    assert "100%" in html
    assert "0.000300 USD" in html
    assert "Open the dataset run" in html
    assert "http://localhost:3001/project/p/datasets/d/runs/r" in html
    assert html.count("<details>") == 0
    assert "invoice_10.txt" in html


def test_false_accept_is_highlighted_and_misses_expand(settings: Settings) -> None:
    html = render(run_row(with_false_accept(perfect_items()), recorded=False), settings)

    assert 'aria-label="status: 9 of 10"' in html
    assert "9/10 (90%)" in html
    assert "border-red-400" in html
    assert html.count("<details>") == 1
    assert "<strong>status</strong>: expected rejected, actual accepted" in html
    assert "Not recorded in Langfuse" in html


def test_field_bars_follow_the_scored_fields() -> None:
    bars = field_bars(run_view(perfect_items(), recorded=False))

    assert [bar.field for bar in bars][-1] == "status"
    assert all(bar.percent == 100 for bar in bars)
