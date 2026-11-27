from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.domain.models import InvoiceStatus, Source, TokenUsage
from app.eval.samples import load_samples
from app.extraction.client import ChatMessage, LLMCall, LLMClientError
from app.intake.text import text_sha256
from app.storage.repository import list_invoices, save_invoice
from app.storage.tables import InvoiceRow, LineItemRow
from tests.integration.conftest import make_client
from tests.unit.test_repository import RAW_TEXT, processed

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = {sample.file: sample for sample in load_samples(ROOT / "data" / "samples")}


class ScriptedClient:
    def __init__(self, *replies: str | LLMClientError) -> None:
        self._replies = list(replies)

    def complete(self, messages: list[ChatMessage]) -> LLMCall:
        reply = self._replies.pop(0)
        if isinstance(reply, LLMClientError):
            raise reply
        return LLMCall(
            content=reply,
            usage=TokenUsage(input_cache_hit=0, input_cache_miss=1000, output=500),
            model_returned="deepseek-flash",
            latency_ms=700,
        )


def post_sample(client: TestClient, file: str) -> dict[str, object]:
    response = client.post("/api/invoices", json={"text": SAMPLES[file].text, "source_name": file})
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def stored(session_factory: sessionmaker[Session], invoice_id: object) -> InvoiceRow:
    with session_factory() as session:
        row = session.get(InvoiceRow, UUID(str(invoice_id)))
        assert row is not None
        session.expunge(row)
        return row


def invoice_count(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(InvoiceRow)) or 0


def test_accepted_invoice_is_stored_with_its_lines(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    body = post_sample(client, "invoice_01.txt")

    assert body["status"] == "accepted"
    row = stored(session_factory, body["id"])
    assert row.status == "accepted"
    assert row.source == "api"
    assert row.source_name == "invoice_01.txt"
    assert row.attempts == 1
    assert len(row.raw_llm_outputs) == 1
    assert row.cost_usd > 0
    with session_factory() as session:
        lines = session.scalars(
            select(LineItemRow)
            .where(LineItemRow.invoice_id == row.id)
            .order_by(LineItemRow.position)
        ).all()
    invoice = body["invoice"]
    assert isinstance(invoice, dict)
    assert [line.description for line in lines] == [
        line["description"] for line in invoice["line_items"]
    ]


def test_get_returns_the_same_body_as_post(client: TestClient) -> None:
    body = post_sample(client, "invoice_05.txt")

    response = client.get(f"/api/invoices/{body['id']}")

    assert response.status_code == 200
    assert response.json() == body


def test_rejected_invoice_returns_200_with_reasons(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    body = post_sample(client, "invoice_04.txt")

    assert body["status"] == "rejected"
    reasons = body["rejection_reasons"]
    assert isinstance(reasons, list)
    assert [reason["code"] for reason in reasons] == ["totals_mismatch"]
    row = stored(session_factory, body["id"])
    assert row.status == "rejected"
    assert row.rejection_reasons[0]["code"] == "totals_mismatch"
    assert row.total == Decimal("4539.00")


def test_invalid_date_is_stored_as_written(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    body = post_sample(client, "invoice_07.txt")

    row = stored(session_factory, body["id"])
    assert row.status == "rejected"
    assert row.invoice_date is None
    assert row.invoice_date_raw == "31/02/2026"


def test_extraction_failure_is_502_and_a_failed_row(
    settings: Settings, session_factory: sessionmaker[Session]
) -> None:
    client = make_client(settings, ScriptedClient("not json", "{}"), session_factory)

    response = client.post("/api/invoices", json={"text": "INVOICE 1"})

    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "extraction_failed"
    assert error["details"]["attempts"] == 2
    row = stored(session_factory, error["invoice_id"])
    assert row.status == "failed"
    assert row.error_code == "extraction_failed"
    assert row.extraction_error == error["details"]["last_error"]
    assert [call["content"] for call in row.raw_llm_outputs] == ["not json", "{}"]
    assert row.input_cache_miss_tokens == 2000
    assert row.cost_usd == Decimal("0.001800")

    stored_body = client.get(f"/api/invoices/{error['invoice_id']}").json()
    assert stored_body["status"] == "failed"
    assert stored_body["error"] == error


def test_llm_unavailable_is_502_and_a_failed_row(
    settings: Settings, session_factory: sessionmaker[Session]
) -> None:
    client = make_client(
        settings, ScriptedClient(LLMClientError("timeout after 30 s")), session_factory
    )

    response = client.post("/api/invoices", json={"text": "INVOICE 2"})

    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "llm_unavailable"
    assert error["details"] == {"reason": "timeout after 30 s"}
    row = stored(session_factory, error["invoice_id"])
    assert row.status == "failed"
    assert row.attempts == 0
    assert row.raw_llm_outputs == []


def test_empty_text_is_422_and_nothing_is_stored(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    response = client.post("/api/invoices", json={"text": "   \n"})

    assert response.status_code == 422
    assert response.json()["error"]["invoice_id"] is None
    assert invoice_count(session_factory) == 0


def test_same_text_twice_is_two_records(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    first = post_sample(client, "invoice_02.txt")
    second = post_sample(client, "invoice_02.txt")

    assert first["id"] != second["id"]
    assert stored(session_factory, first["id"]).text_sha256 == text_sha256(
        stored(session_factory, second["id"]).raw_text
    )
    assert invoice_count(session_factory) == 2


def test_list_filters_by_status(client: TestClient) -> None:
    post_sample(client, "invoice_01.txt")
    rejected = post_sample(client, "invoice_04.txt")
    post_sample(client, "invoice_09.txt")

    response = client.get("/api/invoices", params={"status": "rejected"})

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["status"] for item in items] == ["rejected", "rejected"]
    assert items[1]["id"] == rejected["id"]
    assert items[1]["total"] == "4539.00"


def test_list_is_newest_first_and_pages(client: TestClient) -> None:
    ids = [post_sample(client, file)["id"] for file in ["invoice_01.txt", "invoice_02.txt"]]

    first_page = client.get("/api/invoices", params={"limit": 1}).json()
    second_page = client.get("/api/invoices", params={"limit": 1, "offset": 1}).json()

    assert [item["id"] for item in first_page["items"]] == [ids[1]]
    assert [item["id"] for item in second_page["items"]] == [ids[0]]


def test_eval_records_are_hidden_from_history_only(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    api_record = post_sample(client, "invoice_01.txt")
    eval_record = processed(
        id=UUID(int=42),
        source=Source.EVAL,
        created_at=datetime.now(UTC) + timedelta(seconds=1),
    )
    with session_factory() as session, session.begin():
        save_invoice(session, eval_record, RAW_TEXT, [], None)

    with session_factory() as session:
        history = list_invoices(
            session, status=None, source=None, include_eval=False, limit=50, offset=0
        )
        everything = list_invoices(
            session, status=None, source=None, include_eval=True, limit=50, offset=0
        )
        rejected_eval = list_invoices(
            session,
            status=InvoiceStatus.REJECTED,
            source=Source.EVAL,
            include_eval=True,
            limit=50,
            offset=0,
        )

    assert [str(item.id) for item in history] == [api_record["id"]]
    assert [item.id for item in everything] == [UUID(int=42), UUID(str(api_record["id"]))]
    assert [item.id for item in rejected_eval] == [UUID(int=42)]
    api_eval = client.get("/api/invoices", params={"source": "eval"}).json()["items"]
    assert [item["id"] for item in api_eval] == [str(UUID(int=42))]


def test_quantity_and_money_keep_their_precision(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    record = processed(id=UUID(int=43))
    with session_factory() as session, session.begin():
        save_invoice(session, record, RAW_TEXT, [], None)

    body = client.get(f"/api/invoices/{UUID(int=43)}").json()

    assert body["invoice"]["line_items"][0]["quantity"] == "12.5"
    assert body["invoice"]["line_items"][1]["amount"] == "-10.00"
    assert body["meta"]["cost_usd"] == "0.000272"
    assert body["meta"]["created_at"].startswith("2026-11-27T13:05:00")
