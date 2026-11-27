from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import check_database, check_langfuse, create_app
from app.observability.tracing import LangfuseStatus


def client_with(database_ok: bool, langfuse: LangfuseStatus) -> TestClient:
    app = create_app()
    app.dependency_overrides[check_database] = lambda: database_ok
    app.dependency_overrides[check_langfuse] = lambda: langfuse
    return TestClient(app)


@pytest.fixture
def healthy() -> Iterator[TestClient]:
    yield client_with(database_ok=True, langfuse="ok")


def test_all_dependencies_up(healthy: TestClient) -> None:
    response = healthy.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "langfuse": "ok"}


def test_database_down_is_503() -> None:
    response = client_with(database_ok=False, langfuse="ok").get("/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "database": "unreachable",
        "langfuse": "ok",
    }


@pytest.mark.parametrize("langfuse", ["unreachable", "disabled"])
def test_langfuse_never_fails_the_endpoint(langfuse: LangfuseStatus) -> None:
    response = client_with(database_ok=True, langfuse=langfuse).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "langfuse": langfuse}
