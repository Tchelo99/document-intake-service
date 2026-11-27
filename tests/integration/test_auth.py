"""Bearer-token authentication on /api/* and /ui/process (PRD D-017).

An empty token disables the check; a set token requires `Authorization: Bearer <token>`
on every endpoint that touches the LLM or the stored data. `/health`, the GET pages
of the UI (`/`, `/history`, `/evaluation`) and `/static/*` stay open.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.extraction.replay import ReplayClient
from tests.integration.conftest import database_url_for_tests, make_client

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "s3cret-token"


@pytest.fixture
def auth_settings() -> Settings:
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
        api_bearer_token=SecretStr(TOKEN),
    )


@pytest.fixture
def auth_client(
    auth_settings: Settings,
    replay: ReplayClient,
    session_factory: sessionmaker[Session],
) -> TestClient:
    return make_client(auth_settings, replay, session_factory)


def test_health_is_open_without_token(auth_client: TestClient) -> None:
    response = auth_client.get("/health")
    assert response.status_code == 200


def test_api_rejects_missing_token(auth_client: TestClient) -> None:
    response = auth_client.post("/api/invoices", json={"text": "x"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert response.headers["www-authenticate"].startswith("Bearer")


def test_api_rejects_wrong_token(auth_client: TestClient) -> None:
    response = auth_client.get("/api/invoices", headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


def test_api_rejects_malformed_header(auth_client: TestClient) -> None:
    response = auth_client.get("/api/invoices", headers={"Authorization": f"Token {TOKEN}"})
    assert response.status_code == 401


def test_api_accepts_correct_token(auth_client: TestClient) -> None:
    response = auth_client.get("/api/invoices", headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 200


def test_ui_process_rejects_missing_token(auth_client: TestClient) -> None:
    response = auth_client.post("/ui/process", data={"text": "x"})
    assert response.status_code == 401


def test_ui_get_pages_stay_open(auth_client: TestClient) -> None:
    for path in ("/", "/history", "/evaluation"):
        response = auth_client.get(path)
        assert response.status_code == 200, path
