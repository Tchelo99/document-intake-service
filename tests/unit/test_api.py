from collections.abc import Iterator
from decimal import Decimal
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.schemas import invoice_response
from app.config import Settings, get_settings
from app.dependencies import get_pipeline_deps, get_session
from app.domain.models import FailureCode
from app.extraction.client import ChatMessage, LLMCall
from app.main import create_app
from app.observability.tracing import Tracer
from app.pipeline import PipelineDeps
from app.storage.repository import invoice_to_row
from app.storage.tables import InvoiceRow
from tests.unit.test_repository import RAW_TEXT, failed, processed

INVOICE_ID = UUID("9a7b0000-0000-4000-8000-000000000001")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@db:5432/intake",
        llm_base_url="https://llm.test",
        llm_api_key="sk-test",
        llm_model="deepseek-flash",
        llm_price_input_cache_hit_per_mtok="0.006",
        llm_price_input_cache_miss_per_mtok="0.3",
        llm_price_output_per_mtok="1.2",
        langfuse_ui_url="http://localhost:3001/",
        langfuse_project_id="proj-1",
    )


class BrokenClient:
    def complete(self, messages: list[ChatMessage]) -> LLMCall:
        raise RuntimeError("bug")


class FakeSession:
    """Answers the two reads the routes make."""

    def __init__(self, rows: list[InvoiceRow]) -> None:
        self._rows = {row.id: row for row in rows}

    def get(self, table: type[InvoiceRow], invoice_id: UUID) -> InvoiceRow | None:
        return self._rows.get(invoice_id)

    def scalars(self, query: object) -> list[InvoiceRow]:
        return list(self._rows.values())

    def scalar(self, query: object) -> str | None:
        return next((row.raw_text for row in self._rows.values()), None)


def make_app(settings: Settings, rows: list[InvoiceRow] | None = None) -> FastAPI:
    app = create_app()
    deps = PipelineDeps(
        settings=settings,
        llm=BrokenClient(),
        session_factory=sessionmaker(),
        tracer=Tracer(settings),
    )

    def session() -> Iterator[FakeSession]:
        yield FakeSession(rows or [])

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_pipeline_deps] = lambda: deps
    app.dependency_overrides[get_session] = session
    return app


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(make_app(settings), raise_server_exceptions=False)


def error_of(body: dict[str, dict[str, object]]) -> dict[str, object]:
    return body["error"]


def test_response_serialises_money_and_quantity_as_strings(settings: Settings) -> None:
    body = invoice_response(processed(), settings).model_dump(mode="json")

    assert body["invoice"]["total"] == "4539.00"
    assert body["invoice"]["line_items"][0]["quantity"] == "12.5"
    assert body["invoice"]["line_items"][1]["amount"] == "-10.00"
    assert body["invoice"]["line_items"][1]["quantity"] is None
    assert body["meta"]["cost_usd"] == "0.000272"
    assert body["meta"]["trace_url"] == "http://localhost:3001/project/proj-1/traces/abc123"
    assert body["error"] is None


def test_quantity_keeps_whole_numbers_plain(settings: Settings) -> None:
    record = processed()
    assert record.invoice is not None
    line = record.invoice.line_items[0].model_copy(update={"quantity": Decimal("18450")})
    invoice = record.invoice.model_copy(update={"line_items": [line]})

    body = invoice_response(record.model_copy(update={"invoice": invoice}), settings)

    assert body.model_dump(mode="json")["invoice"]["line_items"][0]["quantity"] == "18450"


def test_no_trace_url_without_project_id(settings: Settings) -> None:
    no_project = settings.model_copy(update={"langfuse_project_id": ""})

    assert invoice_response(processed(), no_project).meta.trace_url is None


def test_failed_record_carries_the_error(settings: Settings) -> None:
    record = failed(FailureCode.LLM_UNAVAILABLE, "timeout after 30 s")

    body = invoice_response(record, settings).model_dump(mode="json")

    assert body["invoice"] is None
    assert body["error"] == {
        "code": "llm_unavailable",
        "message": "The LLM API could not be reached.",
        "details": {"reason": "timeout after 30 s"},
        "invoice_id": str(record.id),
    }


def test_body_not_json_is_422(client: TestClient) -> None:
    response = client.post(
        "/api/invoices", content=b"not json", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    error = error_of(response.json())
    assert error["code"] == "invalid_input"
    assert error["message"] == "Request body is invalid."
    assert error["invoice_id"] is None


def test_missing_text_names_the_field(client: TestClient) -> None:
    response = client.post("/api/invoices", json={"source_name": "a.txt"})

    assert response.status_code == 422
    details = error_of(response.json())["details"]
    assert isinstance(details, dict)
    assert details["field"] == "text"


def test_unknown_field_is_422(client: TestClient) -> None:
    response = client.post("/api/invoices", json={"text": "INVOICE", "extra": 1})

    assert response.status_code == 422


def test_whitespace_text_is_422_with_the_intake_message(client: TestClient) -> None:
    response = client.post("/api/invoices", json={"text": "  \n\t"})

    assert response.status_code == 422
    assert error_of(response.json())["message"] == "Invoice text is empty."


def test_too_long_text_is_422(client: TestClient, settings: Settings) -> None:
    text = "x" * (settings.max_invoice_chars + 1)

    response = client.post("/api/invoices", json={"text": text})

    assert response.status_code == 422
    assert error_of(response.json())["message"] == (
        f"Invoice text is longer than {settings.max_invoice_chars} characters."
    )


def test_unexpected_error_is_500_without_details(client: TestClient) -> None:
    response = client.post("/api/invoices", json={"text": "INVOICE"})

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "Internal error.",
            "details": None,
            "invoice_id": None,
        }
    }


def test_unknown_invoice_is_404(client: TestClient) -> None:
    response = client.get(f"/api/invoices/{INVOICE_ID}")

    assert response.status_code == 404
    assert error_of(response.json())["code"] == "not_found"
    assert error_of(response.json())["message"] == "Invoice not found."


def test_malformed_id_is_422(client: TestClient) -> None:
    assert client.get("/api/invoices/not-a-uuid").status_code == 422


def test_stored_invoice_is_returned(settings: Settings) -> None:
    row = invoice_to_row(processed(), RAW_TEXT, [], None)
    client = TestClient(make_app(settings, [row]))

    response = client.get(f"/api/invoices/{INVOICE_ID}")

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["rejection_reasons"][0]["code"] == "totals_mismatch"


def test_list_returns_summaries(settings: Settings) -> None:
    row = invoice_to_row(processed(), RAW_TEXT, [], None)
    client = TestClient(make_app(settings, [row]))

    response = client.get("/api/invoices", params={"status": "rejected", "limit": 10})

    assert response.status_code == 200
    body = response.json()
    assert body["limit"] == 10
    assert body["offset"] == 0
    assert body["items"][0]["total"] == "4539.00"
    assert body["items"][0]["source"] == "api"


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"status": "lost"}, {"source": "fax"}],
)
def test_list_rejects_bad_query(client: TestClient, params: dict[str, str | int]) -> None:
    response = client.get("/api/invoices", params=params)

    assert response.status_code == 422
    assert error_of(response.json())["code"] == "invalid_input"
