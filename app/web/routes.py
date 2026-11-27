"""HTML pages (PRD §4.10.13): server-rendered with Jinja2, partial updates with HTMX."""

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.api.auth import require_bearer
from app.config import Settings, get_settings
from app.dependencies import get_pipeline_deps, get_session
from app.domain.models import InvoiceStatus, Issue, ProcessedInvoice, Source
from app.eval.compare import SCORED_FIELDS
from app.eval.samples import SAMPLES_DIR
from app.intake.text import InvalidInput
from app.observability.tracing import trace_url
from app.pipeline import PipelineDeps, process_invoice
from app.storage.repository import (
    EvalRunView,
    get_invoice,
    get_raw_text,
    latest_eval_run,
    list_invoices,
)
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


@router.post("/ui/process", response_class=HTMLResponse, dependencies=[Depends(require_bearer)])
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


PAGE_SIZE = 50


@dataclass(frozen=True)
class HistoryFilter:
    status: InvoiceStatus | None
    include_eval: bool
    offset: int

    @classmethod
    def from_query(cls, status: str, include_eval: str, offset: int) -> "HistoryFilter":
        values = {item.value for item in InvoiceStatus}
        return cls(
            status=InvoiceStatus(status) if status in values else None,
            include_eval=include_eval == "on",
            offset=max(offset, 0),
        )

    def query(self, offset: int | None = None) -> str:
        params: dict[str, str | int] = {}
        if self.status is not None:
            params["status"] = self.status.value
        if self.include_eval:
            params["include_eval"] = "on"
        page_offset = self.offset if offset is None else offset
        if page_offset:
            params["offset"] = page_offset
        return urlencode(params)


@router.get("/history", response_class=HTMLResponse)
def history_page(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    status: str = "",
    include_eval: str = "",
    offset: int = 0,
) -> HTMLResponse:
    view = HistoryFilter.from_query(status, include_eval, offset)
    rows = list_invoices(
        session,
        status=view.status,
        source=None,
        include_eval=view.include_eval,
        limit=PAGE_SIZE + 1,
        offset=view.offset,
    )
    context = {
        "rows": rows[:PAGE_SIZE],
        "filter": view,
        "statuses": [item.value for item in InvoiceStatus],
        "previous_query": view.query(max(view.offset - PAGE_SIZE, 0)) if view.offset else None,
        "next_query": view.query(view.offset + PAGE_SIZE) if len(rows) > PAGE_SIZE else None,
        "active": "history",
    }
    template = (
        "partials/history_table.html" if request.headers.get("HX-Request") else "history.html"
    )
    return templates.TemplateResponse(request, template, context)


@router.get("/history/{invoice_id}", response_class=HTMLResponse)
def record_page(
    request: Request,
    invoice_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    status: str = "",
    include_eval: str = "",
    offset: int = 0,
) -> HTMLResponse:
    back = HistoryFilter.from_query(status, include_eval, offset).query()
    processed = get_invoice(session, invoice_id)
    raw_text = get_raw_text(session, invoice_id)
    if processed is None or raw_text is None:
        return templates.TemplateResponse(
            request, "missing.html", {"what": "Invoice", "active": "history"}, status_code=404
        )
    return templates.TemplateResponse(
        request,
        "record.html",
        {
            "result": result_view(processed, raw_text, settings),
            "back_query": back,
            "active": "history",
        },
    )


@dataclass(frozen=True)
class FieldBar:
    field: str
    correct: int
    total: int

    @property
    def percent(self) -> int:
        return round(100 * self.correct / self.total) if self.total else 0


def field_bars(run: EvalRunView) -> list[FieldBar]:
    return [
        FieldBar(
            field=name,
            correct=run.field_accuracy.get(name, {}).get("correct", 0),
            total=run.field_accuracy.get(name, {}).get("total", 0),
        )
        for name in SCORED_FIELDS
    ]


@router.get("/evaluation", response_class=HTMLResponse)
def evaluation_page(
    request: Request, session: Annotated[Session, Depends(get_session)]
) -> HTMLResponse:
    run = latest_eval_run(session)
    return templates.TemplateResponse(
        request,
        "evaluation.html",
        {
            "run": run,
            "bars": field_bars(run) if run else [],
            "active": "evaluation",
        },
    )
