"""HTML pages (PRD §4.10.13): server-rendered with Jinja2, partial updates with HTMX."""

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import Settings, get_settings
from app.dependencies import get_pipeline_deps
from app.domain.models import InvoiceStatus, Issue, ProcessedInvoice, Source
from app.eval.samples import SAMPLES_DIR
from app.intake.text import InvalidInput
from app.observability.tracing import trace_url
from app.pipeline import PipelineDeps, process_invoice
from app.validation.validate import RULE_LABELS, RULE_OF_REASON

WEB_DIR = Path(__file__).resolve().parent
INVOICES_DIR = SAMPLES_DIR / "invoices"
SAMPLE_FILE = re.compile(r"^invoice_\d{2}\.txt$")

templates = Jinja2Templates(directory=WEB_DIR / "templates")


def money(value: Decimal | None) -> str:
    return "—" if value is None else f"{value:,.2f}"


def quantity(value: Decimal | None) -> str:
    return "—" if value is None else format(value.normalize(), "f")


def usd(value: Decimal) -> str:
    return f"{value:.6f}"


templates.env.filters.update(money=money, quantity=quantity, usd=usd)
router = APIRouter(include_in_schema=False)


@dataclass(frozen=True)
class CheckRow:
    label: str
    passed: bool | None
    reasons: list[Issue]


@dataclass(frozen=True)
class ResultView:
    processed: ProcessedInvoice
    text: str
    checks: list[CheckRow]
    trace_url: str | None

    @property
    def status(self) -> str:
        return self.processed.status.value


def result_view(processed: ProcessedInvoice, text: str, settings: Settings) -> ResultView:
    reasons_by_rule: dict[str, list[Issue]] = {}
    for reason in processed.rejection_reasons:
        reasons_by_rule.setdefault(RULE_OF_REASON.get(reason.code, ""), []).append(reason)
    checks = [
        CheckRow(
            label=RULE_LABELS.get(check.rule, check.rule),
            passed=check.passed,
            reasons=reasons_by_rule.get(check.rule, []),
        )
        for check in processed.checks
    ]
    return ResultView(
        processed=processed,
        text=text,
        checks=checks,
        trace_url=trace_url(settings, processed.trace_id),
    )


def sample_files() -> list[str]:
    return sorted(path.name for path in INVOICES_DIR.glob("invoice_*.txt"))


@router.get("/", response_class=HTMLResponse)
def process_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "process.html", {"samples": sample_files(), "text": "", "active": "process"}
    )


@router.get("/ui/samples", response_class=HTMLResponse)
def sample_text(request: Request, sample: str = "") -> HTMLResponse:
    """The textarea filled with one sample; HTMX sends the select's value as `sample`."""
    if not sample:
        return templates.TemplateResponse(
            request, "partials/sample_textarea.html", {"text": "", "source_name": ""}
        )
    path = INVOICES_DIR / sample
    if not SAMPLE_FILE.fullmatch(sample) or not path.is_file():
        return templates.TemplateResponse(
            request, "partials/not_found.html", {"what": "Sample"}, status_code=404
        )
    return templates.TemplateResponse(
        request,
        "partials/sample_textarea.html",
        {"text": path.read_text(encoding="utf-8"), "source_name": sample},
    )


@router.post("/ui/process", response_class=HTMLResponse)
def process_form(
    request: Request,
    deps: Annotated[PipelineDeps, Depends(get_pipeline_deps)],
    settings: Annotated[Settings, Depends(get_settings)],
    text: Annotated[str, Form()] = "",
    source_name: Annotated[str, Form()] = "",
) -> HTMLResponse:
    try:
        processed = process_invoice(
            text, source=Source.UI, source_name=source_name or None, deps=deps
        )
    except InvalidInput as error:
        return templates.TemplateResponse(
            request,
            "partials/form_error.html",
            {"message": str(error)},
            headers={"HX-Retarget": "#form-error", "HX-Reswap": "innerHTML"},
        )
    return templates.TemplateResponse(
        request,
        "partials/result_panel.html",
        {"result": result_view(processed, text, settings), "failed": InvoiceStatus.FAILED},
    )
