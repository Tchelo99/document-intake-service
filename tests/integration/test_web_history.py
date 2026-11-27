from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.domain.models import InvoiceStatus, Source
from app.storage.repository import save_invoice
from tests.unit.test_repository import RAW_TEXT, processed


def store(
    session_factory: sessionmaker[Session], count: int, base: int, **changes: object
) -> list[UUID]:
    start = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
    ids = []
    with session_factory() as session, session.begin():
        for index in range(count):
            invoice_id = UUID(int=base + index)
            record = processed(
                id=invoice_id, created_at=start + timedelta(minutes=index), **changes
            )
            save_invoice(session, record, RAW_TEXT, [], None)
            ids.append(invoice_id)
    return ids


def test_status_filter_and_eval_records(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    rejected = store(session_factory, 1, base=1000)
    accepted = store(
        session_factory, 1, base=2000, status=InvoiceStatus.ACCEPTED, rejection_reasons=[]
    )
    from_eval = store(session_factory, 1, base=3000, source=Source.EVAL)

    only_rejected = client.get("/history", params={"status": "rejected"}).text
    everything = client.get("/history", params={"include_eval": "on"}).text

    assert f"/history/{rejected[0]}" in only_rejected
    assert f"/history/{accepted[0]}" not in only_rejected
    assert f"/history/{from_eval[0]}" not in only_rejected
    assert f"/history/{from_eval[0]}" in everything


def test_fifty_per_page_with_next_and_previous(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = store(session_factory, 51, base=5000)

    first = client.get("/history").text
    second = client.get("/history", params={"offset": 50}).text

    assert first.count('href="/history/') == 50
    assert "Next →" in first
    assert "← Previous" not in first
    assert f"/history/{ids[0]}" not in first
    assert f"/history/{ids[0]}" in second
    assert "← Previous" in second
    assert "Next →" not in second


def test_record_page_opens_a_stored_invoice(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    [invoice_id] = store(session_factory, 1, base=7000)

    response = client.get(f"/history/{invoice_id}")

    assert response.status_code == 200
    assert "Rejected" in response.text
    assert RAW_TEXT.strip().splitlines()[0] in response.text
