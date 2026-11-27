"""intake -> extract -> normalise -> validate -> persist (PRD §4.10.9)."""

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.domain.models import (
    FAILURE_MESSAGES,
    FailureCode,
    InvoiceStatus,
    NormalisedInvoice,
    ProcessedInvoice,
    Source,
    ValidationOutcome,
    failure_details,
)
from app.extraction.client import ChatMessage, LLMCall, LLMClient
from app.extraction.extract import (
    ExtractionFailed,
    LLMUnavailable,
    SchemaError,
    extract,
    parse_raw_extraction,
)
from app.extraction.prompt import load_prompt
from app.intake.text import clean_text
from app.normalise.invoice import normalise_invoice
from app.observability.cost import Prices, cost_usd, total_usage
from app.observability.tracing import Tracer
from app.storage.repository import save_invoice
from app.validation.validate import validate


@dataclass(frozen=True)
class PipelineDeps:
    settings: Settings
    llm: LLMClient
    session_factory: sessionmaker[Session]
    tracer: Tracer


@dataclass(frozen=True)
class Failure:
    code: FailureCode
    error: str


@dataclass(frozen=True)
class StepsResult:
    """Outcome of extract, normalise and validate: either invoice and outcome, or a failure."""

    calls: list[LLMCall]
    invoice: NormalisedInvoice | None
    outcome: ValidationOutcome | None
    failure: Failure | None


def process_invoice(
    text: str,
    *,
    source: Source,
    source_name: str | None,
    deps: PipelineDeps,
    eval_run_id: UUID | None = None,
) -> ProcessedInvoice:
    """Never raises for FAILED; raises InvalidInput (nothing stored) and database errors."""
    started = time.perf_counter()
    settings = deps.settings
    metadata = {
        "source": source.value,
        "prompt_version": settings.prompt_version,
        "model": settings.llm_model,
    }
    with deps.tracer.trace(
        "process_invoice", metadata=metadata, tags=[f"source:{source}"]
    ) as trace:
        with deps.tracer.span("intake"):
            cleaned = clean_text(text, settings.max_invoice_chars)
        steps = run_steps(cleaned, settings=settings, llm=deps.llm, tracer=deps.tracer)
        with deps.tracer.span("persist"):
            processed = build_processed(
                steps,
                source=source,
                source_name=source_name,
                settings=settings,
                latency_ms=_elapsed_ms(started),
                trace_id=trace.trace_id,
            )
            with deps.session_factory() as session, session.begin():
                save_invoice(session, processed, cleaned, steps.calls, eval_run_id)
        trace.update(
            output={"status": processed.status.value, "invoice_id": str(processed.id)},
            tags=[f"status:{processed.status}", f"source:{source}"],
        )
    return processed


def run_steps(cleaned: str, *, settings: Settings, llm: LLMClient, tracer: Tracer) -> StepsResult:
    client = TracedClient(llm, tracer, settings)
    with tracer.span("extract"):
        try:
            result = extract(cleaned, client, load_prompt(settings.prompt_version))
        except ExtractionFailed as error:
            failure = Failure(FailureCode.EXTRACTION_FAILED, error.last_error)
            return StepsResult(calls=error.calls, invoice=None, outcome=None, failure=failure)
        except LLMUnavailable as error:
            failure = Failure(FailureCode.LLM_UNAVAILABLE, error.reason)
            return StepsResult(calls=error.calls, invoice=None, outcome=None, failure=failure)
    with tracer.span("normalise"):
        invoice, normalise_warnings = normalise_invoice(result.raw)
    with tracer.span("validate"):
        outcome = validate(invoice, normalise_warnings)
    return StepsResult(calls=result.calls, invoice=invoice, outcome=outcome, failure=None)


def build_processed(
    steps: StepsResult,
    *,
    source: Source,
    source_name: str | None,
    settings: Settings,
    latency_ms: int,
    trace_id: str | None,
) -> ProcessedInvoice:
    tokens = total_usage(steps.calls)
    attempts = len(steps.calls)
    outcome = steps.outcome
    failure = steps.failure
    return ProcessedInvoice(
        id=uuid4(),
        created_at=datetime.now(UTC),
        source=source,
        source_name=source_name,
        status=InvoiceStatus.FAILED if outcome is None else outcome.status,
        invoice=steps.invoice,
        rejection_reasons=[] if outcome is None else outcome.rejection_reasons,
        warnings=[] if outcome is None else outcome.warnings,
        checks=[] if outcome is None else outcome.checks,
        error_code=None if failure is None else failure.code.value,
        error_message=None if failure is None else FAILURE_MESSAGES[failure.code],
        error_details=None
        if failure is None
        else failure_details(failure.code, attempts, failure.error),
        model=settings.llm_model,
        model_returned=steps.calls[-1].model_returned if steps.calls else None,
        prompt_version=settings.prompt_version,
        attempts=attempts,
        tokens=tokens,
        cost_usd=cost_usd(tokens, Prices.from_settings(settings)),
        latency_ms=latency_ms,
        llm_latency_ms=sum(call.latency_ms for call in steps.calls),
        trace_id=trace_id,
    )


class TracedClient:
    """Records each LLM call as a generation (extract.call_1, extract.call_2)."""

    def __init__(self, inner: LLMClient, tracer: Tracer, settings: Settings) -> None:
        self._inner = inner
        self._tracer = tracer
        self._settings = settings
        self._prices = Prices.from_settings(settings)
        self._count = 0

    def complete(self, messages: list[ChatMessage]) -> LLMCall:
        call = self._inner.complete(messages)
        self._count += 1
        self._tracer.generation(
            f"extract.call_{self._count}",
            model=self._settings.llm_model,
            prompt_version=self._settings.prompt_version,
            input=messages,
            call=call,
            cost=cost_usd(call.usage, self._prices),
            error=_schema_error(call.content),
        )
        return call


def _schema_error(content: str) -> str | None:
    try:
        parse_raw_extraction(content)
    except SchemaError as error:
        return str(error)
    return None


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
