from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.extraction.client import DeepSeekClient
from app.observability.tracing import Tracer
from app.pipeline import PipelineDeps
from app.storage.db import get_engine, make_session_factory


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return make_session_factory(get_engine(get_settings().database_url))


@lru_cache
def get_pipeline_deps() -> PipelineDeps:
    settings = get_settings()
    return PipelineDeps(
        settings=settings,
        llm=DeepSeekClient(settings),
        session_factory=get_session_factory(),
        tracer=Tracer(settings),
    )


def get_session() -> Iterator[Session]:
    with get_session_factory()() as session:
        yield session
