from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.models import Check, FailureCode, InvoiceStatus, Issue, ProcessedInvoice
from app.web.routes import result_view, templates
from tests.unit.test_api import make_app
from tests.unit.test_api import settings as api_settings
from tests.unit.test_repository import RAW_TEXT, failed, processed

settings = api_settings

TOTALS_MESSAGE = (
    "Line items plus tax do not add up to the stated total: "
    "3860.00 + 579.00 = 4439.00, stated 4539.00, difference -100.00."
)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(make_app(settings), raise_server_exceptions=False)


def rejected_record() -> ProcessedInvoice:
    return processed(
        rejection_reasons=[Issue(code="totals_mismatch", field="total", message=TOTALS_MESSAGE)],
        checks=[
            Check(rule="required_fields", passed=True),
            Check(rule="invoice_date_valid", passed=True),
            Check(rule="totals_match", passed=False),
        ],
    )


def render_panel(record: ProcessedInvoice, settings: Settings) -> str:
    template = templates.env.get_template("partials/result_panel.html")
    return template.render(result=result_view(record, RAW_TEXT, settings))


def test_process_page_has_the_form_and_pinned_htmx(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    html = response.text
    assert 'hx-post="/ui/process"' in html
    assert '<label for="text"' in html
    assert '<option value="invoice_04.txt">' in html
    assert "htmx.org@2.0.11/dist/htmx.min.js" in html
    assert (
        'integrity="sha384-2OatzQy1H+Zd/IIrjr1TcuDGqLXeHhbooAyJY1KdQMKnr4LZ22k31GBLdYKHmVjg"'
        in html
    )
    assert 'aria-current="page"' in html
    assert "/static/app.css" in html
    assert '<main id="main"' in html


def test_sample_fills_the_textarea(client: TestClient) -> None:
    response = client.get("/ui/samples", params={"sample": "invoice_04.txt"})

    assert response.status_code == 200
    assert 'id="invoice-text"' in response.text
    assert 'value="invoice_04.txt"' in response.text


def test_empty_sample_gives_an_empty_textarea(client: TestClient) -> None:
    response = client.get("/ui/samples", params={"sample": ""})

    assert response.status_code == 200
    assert "></textarea>" in response.text


@pytest.mark.parametrize("sample", ["invoice_99.txt", "../expected.json", "README.txt"])
def test_unknown_or_unsafe_sample_is_404(client: TestClient, sample: str) -> None:
    assert client.get("/ui/samples", params={"sample": sample}).status_code == 404


def test_empty_text_shows_the_error_beside_the_textarea(client: TestClient) -> None:
    response = client.post("/ui/process", data={"text": "  \n"})

    assert response.status_code == 200
    assert response.headers["HX-Retarget"] == "#form-error"
    assert 'role="alert"' in response.text
    assert "Invoice text is empty." in response.text


def test_reasons_are_attached_to_their_rule(settings: Settings) -> None:
    view = result_view(rejected_record(), RAW_TEXT, settings)

    assert [(row.label, row.passed) for row in view.checks] == [
        ("Required fields present", True),
        ("Invoice date is a valid date", True),
        ("Line items plus tax equal the total", False),
    ]
    assert [reason.code for reason in view.checks[2].reasons] == ["totals_mismatch"]
    assert view.checks[0].reasons == []


def test_rejected_panel_shows_the_failed_check_and_its_message(settings: Settings) -> None:
    html = render_panel(rejected_record(), settings)

    assert "Rejected" in html
    assert "Line items plus tax equal the total" in html
    assert TOTALS_MESSAGE in html
    assert "Failed:" in html
    assert "4,539.00" in html
    assert '<th scope="col"' in html
    assert "<caption" in html
    assert "0.000272 USD" in html
    assert 'href="/history/9a7b0000-0000-4000-8000-000000000001"' in html
    assert "http://localhost:3001/project/proj-1/traces/abc123" in html
    assert 'id="form-error" hx-swap-oob="true"' in html


def test_failed_panel_shows_the_error(settings: Settings) -> None:
    record = failed(FailureCode.LLM_UNAVAILABLE, "timeout after 30 s")

    html = render_panel(record, settings)

    assert "Failed" in html
    assert "The LLM API could not be reached." in html
    assert "timeout after 30 s" in html
    assert "Line items" not in html


def test_original_text_is_escaped(settings: Settings) -> None:
    view = result_view(rejected_record(), "<script>alert(1)</script>", settings)

    html = templates.env.get_template("partials/result_panel.html").render(result=view)

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_status_word_matches_the_record(settings: Settings) -> None:
    accepted = processed(status=InvoiceStatus.ACCEPTED, rejection_reasons=[], id=UUID(int=5))

    assert "Accepted" in render_panel(accepted, settings)
