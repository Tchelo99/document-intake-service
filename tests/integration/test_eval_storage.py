from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from app.domain.models import Source
from app.eval.compare import summarise
from app.storage.repository import (
    EvalRunStart,
    create_eval_run,
    finish_eval_run,
    latest_eval_run,
    list_invoices,
    save_invoice,
)
from tests.unit.test_eval_storage import SAMPLES, eval_item
from tests.unit.test_repository import RAW_TEXT, processed


def start(run_name: str, started_at: datetime) -> EvalRunStart:
    return EvalRunStart(
        run_name=run_name,
        started_at=started_at,
        mode="replay",
        model="deepseek-flash",
        prompt_version="v1",
        git_sha="abc1234",
        dataset_name="invoice-samples-v0.1",
    )


def test_run_is_stored_with_its_results_and_invoices(
    session_factory: sessionmaker[Session],
) -> None:
    now = datetime.now(UTC)
    with session_factory() as session, session.begin():
        run_id = create_eval_run(session, start("deepseek-flash-v1-abc1234-replay", now))
        invoice_id = UUID(int=4)
        save_invoice(session, processed(id=invoice_id, source=Source.EVAL), RAW_TEXT, [], run_id)
        items = [eval_item(SAMPLES["invoice_04.txt"], invoice_id)]
        finish_eval_run(
            session,
            run_id,
            summarise([item.run for item in items]),
            items,
            "unreachable",
            None,
        )

    with session_factory() as session:
        view = latest_eval_run(session)
        history = list_invoices(
            session, status=None, source=None, include_eval=False, limit=50, offset=0
        )

    assert view is not None
    assert view.id == run_id
    assert view.finished_at is not None
    assert view.langfuse_status == "unreachable"
    assert view.field_accuracy["status"] == {"correct": 1, "total": 1}
    assert [result.file for result in view.results] == ["invoice_04.txt"]
    assert view.results[0].invoice_id == invoice_id
    assert view.results[0].cause_match is True
    assert history == []


def test_latest_skips_unfinished_runs(session_factory: sessionmaker[Session]) -> None:
    now = datetime.now(UTC)
    with session_factory() as session, session.begin():
        finished = create_eval_run(session, start("finished", now - timedelta(minutes=5)))
        summary = summarise([eval_item(SAMPLES["invoice_01.txt"], UUID(int=1)).run])
        finish_eval_run(session, finished, summary, [], "recorded", "u")
        create_eval_run(session, start("still running", now))

    with session_factory() as session:
        view = latest_eval_run(session)

    assert view is not None
    assert view.run_name == "finished"
    assert view.results == []
    assert view.langfuse_run_url == "u"
