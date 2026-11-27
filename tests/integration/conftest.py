"""Integration tests run in the `test` compose service against `<POSTGRES_DB>_test` (D-014).

The schema is rebuilt from db/init.sql once per session and the tables are emptied before
every test. Anything but a database whose name ends in `_test` stops the run.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.dependencies import get_pipeline_deps, get_session
from app.extraction.client import LLMClient
from app.extraction.replay import ReplayClient
from app.main import create_app
from app.observability.tracing import Tracer
from app.pipeline import PipelineDeps
from app.storage.db import make_session_factory

ROOT = Path(__file__).resolve().parents[2]
TABLES = "eval_results, line_items, invoices, eval_runs"


def database_url_for_tests() -> str:
    url = os.environ.get("DATABASE_URL", "")
    database = make_url(url).database if url else None
    if not database or not database.endswith("_test"):
        pytest.exit(f"integration tests need a *_test database, got {database!r}", returncode=2)
    return url


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = make_url(database_url_for_tests())
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        exists = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        )
        if not exists:
            connection.exec_driver_sql(f'CREATE DATABASE "{url.database}"')
    admin.dispose()

    engine = create_engine(url)
    schema = (ROOT / "db" / "init.sql").read_text(encoding="utf-8")
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP SCHEMA public CASCADE")
        connection.exec_driver_sql("CREATE SCHEMA public")
        connection.exec_driver_sql(schema)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    with engine.begin() as connection:
        connection.exec_driver_sql(f"TRUNCATE {TABLES}")
    return make_session_factory(engine)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url=database_url_for_tests(),
        llm_base_url="https://llm.test",
        llm_api_key="sk-test",
        llm_model="deepseek-flash",
        prompt_version="v1",
        llm_price_input_cache_hit_per_mtok="0.006",
        llm_price_input_cache_miss_per_mtok="0.3",
        llm_price_output_per_mtok="1.2",
        langfuse_host="",
    )


@pytest.fixture
def replay() -> ReplayClient:
    return ReplayClient(ROOT / "tests" / "fixtures" / "llm_responses")


def make_client(
    settings: Settings, llm: LLMClient, session_factory: sessionmaker[Session]
) -> TestClient:
    app: FastAPI = create_app()
    deps = PipelineDeps(
        settings=settings, llm=llm, session_factory=session_factory, tracer=Tracer(settings)
    )

    def session() -> Iterator[Session]:
        with session_factory() as db_session:
            yield db_session

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_pipeline_deps] = lambda: deps
    app.dependency_overrides[get_session] = session
    return TestClient(app)


@pytest.fixture
def client(
    settings: Settings, replay: ReplayClient, session_factory: sessionmaker[Session]
) -> TestClient:
    return make_client(settings, replay, session_factory)
