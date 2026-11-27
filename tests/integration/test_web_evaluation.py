from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.eval.runner import run_eval
from app.eval.samples import load_samples
from app.extraction.replay import ReplayClient
from app.observability.tracing import Tracer
from app.pipeline import PipelineDeps

ROOT = Path(__file__).resolve().parents[2]


def test_evaluation_page_shows_the_latest_run(
    client: TestClient,
    settings: Settings,
    replay: ReplayClient,
    session_factory: sessionmaker[Session],
) -> None:
    deps = PipelineDeps(
        settings=settings.model_copy(update={"git_sha": "web1234"}),
        llm=replay,
        session_factory=session_factory,
        tracer=Tracer(settings),
    )
    run_eval(replay=True, deps=deps, samples=load_samples(ROOT / "data" / "samples"))

    html = client.get("/evaluation").text

    assert "deepseek-flash-v1-web1234-replay" in html
    assert html.count("10/10 (100%)") == 8
    assert "Replay latency is pipeline time only" in html
    assert "invoice_04.txt" in html
