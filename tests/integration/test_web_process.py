from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.storage.tables import InvoiceRow

ROOT = Path(__file__).resolve().parents[2]
INVOICE_04 = (ROOT / "data" / "samples" / "invoices" / "invoice_04.txt").read_text(encoding="utf-8")


def test_processing_invoice_04_shows_rejected_and_stores_a_ui_record(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    response = client.post(
        "/ui/process", data={"text": INVOICE_04, "source_name": "invoice_04.txt"}
    )

    assert response.status_code == 200
    html = response.text
    assert "Rejected" in html
    assert "Line items plus tax equal the total" in html
    assert "difference -100.00" in html
    with session_factory() as session:
        row = session.scalars(select(InvoiceRow)).one()
    assert row.source == "ui"
    assert row.source_name == "invoice_04.txt"
    assert row.status == "rejected"
    assert f'href="/history/{row.id}"' in html
