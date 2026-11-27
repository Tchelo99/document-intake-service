import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.models import InvoiceStatus
from app.storage.repository import invoice_to_row
from app.web.routes import HistoryFilter
from tests.unit.test_api import make_app
from tests.unit.test_api import settings as api_settings
from tests.unit.test_repository import RAW_TEXT, processed

settings = api_settings
RECORD_ID = "9a7b0000-0000-4000-8000-000000000001"


@pytest.fixture
def client(settings: Settings) -> TestClient:
    row = invoice_to_row(processed(), RAW_TEXT, [], None)
    return TestClient(make_app(settings, [row]), raise_server_exceptions=False)


def test_filter_query_round_trip() -> None:
    view = HistoryFilter.from_query("rejected", "on", 50)

    assert view.status == InvoiceStatus.REJECTED
    assert view.include_eval
    assert view.query() == "status=rejected&include_eval=on&offset=50"
    assert view.query(0) == "status=rejected&include_eval=on"


def test_unknown_status_means_all_and_negative_offset_is_zero() -> None:
    view = HistoryFilter.from_query("lost", "", -5)

    assert view.status is None
    assert not view.include_eval
    assert view.query() == ""


def test_history_page_lists_records_with_links(client: TestClient) -> None:
    response = client.get("/history", params={"status": "rejected"})

    assert response.status_code == 200
    html = response.text
    assert "<h1" in html and "History" in html
    assert '<option value="rejected" selected>' in html
    assert f'href="/history/{RECORD_ID}?status=rejected"' in html
    assert "Gulf Office Supplies" in html
    assert "4,539.00" in html
    assert 'hx-push-url="true"' in html
    assert 'aria-current="page"' in html


def test_htmx_request_gets_only_the_table(client: TestClient) -> None:
    response = client.get("/history", headers={"HX-Request": "true"})

    assert response.status_code == 200
    assert response.text.lstrip().startswith('<div id="history-table"')
    assert "<html" not in response.text


def test_record_page_shows_the_result_panel_and_keeps_the_filter(client: TestClient) -> None:
    response = client.get(f"/history/{RECORD_ID}", params={"status": "rejected"})

    assert response.status_code == 200
    html = response.text
    assert 'href="/history?status=rejected"' in html
    assert "Back to history" in html
    assert "Rejected" in html
    assert "Line items" in html
    assert "INVOICE" in html


def test_unknown_record_is_a_404_page(client: TestClient) -> None:
    response = client.get("/history/00000000-0000-4000-8000-000000000000")

    assert response.status_code == 404
    assert "Invoice not found" in response.text
