from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.eval.compare import SCORED_FIELDS
from app.eval.runner import run_eval
from app.eval.samples import load_samples
from app.extraction.replay import ReplayClient
from app.observability.tracing import Tracer
from app.pipeline import PipelineDeps
from app.storage.repository import latest_eval_run
from app.storage.tables import InvoiceRow

ROOT = Path(__file__).resolve().parents[2]


def test_replay_run_scores_every_field_and_is_stored(
    settings: Settings, replay: ReplayClient, session_factory: sessionmaker[Session]
) -> None:
    deps = PipelineDeps(
        settings=settings.model_copy(update={"git_sha": "abc1234"}),
        llm=replay,
        session_factory=session_factory,
        tracer=Tracer(settings),
    )

    outcome = run_eval(
        replay=True,
        deps=deps,
        samples=load_samples(ROOT / "data" / "samples"),
        as_written_dir=ROOT / "tests" / "fixtures" / "as_written",
    )

    summary = outcome.summary
    assert outcome.run_name == "deepseek-flash-v1-abc1234-replay"
    assert summary.items == 10
    assert summary.field_correct == dict.fromkeys(SCORED_FIELDS, 10)
    assert summary.exact_matches == 10
    assert summary.false_accepts == 0
    assert summary.cause_matches == 3
    assert summary.schema_failures == 0
    assert summary.cost_total_usd > 0

    with session_factory() as session:
        view = latest_eval_run(session)
        invoices = session.scalars(select(InvoiceRow).order_by(InvoiceRow.source_name)).all()

    assert view is not None
    assert view.id == outcome.run_id
    assert view.mode == "replay"
    assert len(view.results) == 10
    assert all(result.exact_match for result in view.results)
    assert [row.source for row in invoices] == ["eval"] * 10
    assert {row.eval_run_id for row in invoices} == {outcome.run_id}
    assert {result.invoice_id for result in view.results} == {row.id for row in invoices}
