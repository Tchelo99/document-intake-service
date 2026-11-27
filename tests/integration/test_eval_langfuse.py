from collections.abc import Callable
from pathlib import Path

import pytest
from langfuse import Langfuse
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.eval import runner
from app.eval.runner import run_eval
from app.eval.samples import Sample, load_samples
from app.extraction.replay import ReplayClient
from app.observability.tracing import Tracer
from app.pipeline import PipelineDeps
from app.storage.repository import EvalItem, latest_eval_run
from app.storage.tables import InvoiceRow

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = load_samples(ROOT / "data" / "samples")
RUN_URL = "http://localhost:3001/project/p/datasets/d/runs/r"


class ReachableTracer(Tracer):
    def is_reachable(self) -> bool:
        return True


def deps_with_langfuse(
    settings: Settings, replay: ReplayClient, session_factory: sessionmaker[Session]
) -> PipelineDeps:
    langfuse_settings = settings.model_copy(
        update={
            "langfuse_host": "http://langfuse.test",
            "langfuse_public_key": "pk-test",
            "langfuse_secret_key": SecretStr("sk-test"),
        }
    )
    tracer = ReachableTracer(langfuse_settings)
    assert tracer.client is not None
    return PipelineDeps(
        settings=settings, llm=replay, session_factory=session_factory, tracer=tracer
    )


def fake_experiment(
    stop_after: int | None,
) -> Callable[..., str | None]:
    def run(
        client: Langfuse,
        *,
        samples: list[Sample],
        evaluate: Callable[[Sample], EvalItem],
        **kwargs: object,
    ) -> str | None:
        for index, sample in enumerate(samples):
            if stop_after is not None and index == stop_after:
                raise RuntimeError("langfuse went away")
            evaluate(sample)
        return RUN_URL

    return run


def invoice_count(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(InvoiceRow)) or 0


def test_recorded_run_keeps_the_run_url(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    replay: ReplayClient,
    session_factory: sessionmaker[Session],
) -> None:
    monkeypatch.setattr(runner, "run_langfuse_experiment", fake_experiment(None))

    outcome = run_eval(
        replay=True, deps=deps_with_langfuse(settings, replay, session_factory), samples=SAMPLES
    )

    assert outcome.langfuse_status == "recorded"
    assert outcome.langfuse_run_url == RUN_URL
    assert outcome.summary.exact_matches == 10
    with session_factory() as session:
        view = latest_eval_run(session)
    assert view is not None
    assert view.langfuse_status == "recorded"
    assert view.langfuse_run_url == RUN_URL
    assert invoice_count(session_factory) == 10


def test_failed_experiment_falls_back_without_repeating_items(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    replay: ReplayClient,
    session_factory: sessionmaker[Session],
) -> None:
    monkeypatch.setattr(runner, "run_langfuse_experiment", fake_experiment(3))

    outcome = run_eval(
        replay=True, deps=deps_with_langfuse(settings, replay, session_factory), samples=SAMPLES
    )

    assert outcome.langfuse_status == "unreachable"
    assert outcome.langfuse_run_url is None
    assert outcome.summary.items == 10
    assert outcome.summary.exact_matches == 10
    assert [item.run.comparison.file for item in outcome.items] == [s.file for s in SAMPLES]
    assert invoice_count(session_factory) == 10


def test_unreachable_langfuse_uses_the_plain_loop(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    replay: ReplayClient,
    session_factory: sessionmaker[Session],
) -> None:
    def must_not_run(*args: object, **kwargs: object) -> str | None:
        raise AssertionError("the experiment must not run when Langfuse is unreachable")

    monkeypatch.setattr(runner, "run_langfuse_experiment", must_not_run)
    deps = PipelineDeps(
        settings=settings, llm=replay, session_factory=session_factory, tracer=Tracer(settings)
    )

    outcome = run_eval(replay=True, deps=deps, samples=SAMPLES)

    assert outcome.langfuse_status == "unreachable"
    assert outcome.summary.exact_matches == 10
