"""intake -> extract -> normalise -> validate -> persist (PRD §4.10.9)."""

import logging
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
from app.extraction.client import ChatMessage, LLMCall, LLMClient, LLMClientError
from app.extraction.extract import (
    ExtractionFailed,
    LLMUnavailable,
    SchemaError,
    extract,
    parse_raw_extraction,
)
from app.extraction.prompt import load_prompt
from app.intake.text import clean_text, text_sha256
from app.normalise.invoice import normalise_invoice
from app.observability.cost import Prices, cost_usd, total_usage
from app.observability.tracing import Tracer
from app.storage.repository import save_invoice
from app.validation.validate import validate

TRACE_NAME = "invoice-intake"

logger = logging.getLogger(__name__)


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
        "git_sha": settings.git_sha,
    }
    with deps.tracer.trace(
        TRACE_NAME,
        metadata=metadata,
        tags=[f"source:{source}"],
        input={"text": text, "source_name": source_name},
    ) as trace:
        with deps.tracer.span("intake", input={"chars": len(text), "source": source.value}) as span:
            cleaned = clean_text(text, settings.max_invoice_chars)
            span.set_output({"chars": len(cleaned), "text_sha256": text_sha256(cleaned)})
        steps = run_steps(cleaned, settings=settings, llm=deps.llm, tracer=deps.tracer)
        with deps.tracer.span("persist") as span:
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
            span.set_output({"invoice_id": str(processed.id)})
        trace.update(
            output={"status": processed.status.value, "invoice_id": str(processed.id)},
            tags=[f"status:{processed.status}", f"source:{source}"],
        )
    log_processed(processed)
    return processed


def run_steps(cleaned: str, *, settings: Settings, llm: LLMClient, tracer: Tracer) -> StepsResult:
    client = TracedClient(llm, tracer, settings)
    with tracer.span("extract") as span:
        try:
            result = extract(cleaned, client, load_prompt(settings.prompt_version))
        except ExtractionFailed as error:
            span.set_output(
                {"error_code": FailureCode.EXTRACTION_FAILED, "error": error.last_error}
            )
            failure = Failure(FailureCode.EXTRACTION_FAILED, error.last_error)
            return StepsResult(calls=error.calls, invoice=None, outcome=None, failure=failure)
        except LLMUnavailable as error:
            span.set_output({"error_code": FailureCode.LLM_UNAVAILABLE, "error": error.reason})
            failure = Failure(FailureCode.LLM_UNAVAILABLE, error.reason)
            return StepsResult(calls=error.calls, invoice=None, outcome=None, failure=failure)
        span.set_output(result.raw.model_dump(mode="json"))
    with tracer.span("normalise", input=result.raw.model_dump(mode="json")) as span:
        invoice, normalise_warnings = normalise_invoice(result.raw)
        span.set_output(
            {
                "invoice": invoice.model_dump(mode="json"),
                "warnings": [warning.model_dump(mode="json") for warning in normalise_warnings],
            }
        )
    with tracer.span("validate") as span:
        outcome = validate(invoice, normalise_warnings)
        span.set_output(outcome.model_dump(mode="json"))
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
        self._count += 1
        with self._tracer.generation(
            f"extract.call_{self._count}",
            model=self._settings.llm_model,
            prompt_version=self._settings.prompt_version,
            input=messages,
        ) as generation:
            try:
                call = self._inner.complete(messages)
            except LLMClientError as error:
                generation.fail(error.reason)
                raise
            generation.record(call, cost_usd(call.usage, self._prices), _schema_error(call.content))
        return call


def log_processed(processed: ProcessedInvoice) -> None:
    """One invoice_processed line; never the invoice text or LLM content (PRD §4.10.12)."""
    logger.info(
        "invoice_processed",
        extra={
            "invoice_id": str(processed.id),
            "source": processed.source.value,
            "status": processed.status.value,
            "attempts": processed.attempts,
            "tokens": processed.tokens.model_dump(),
            "cost_usd": f"{processed.cost_usd:.6f}",
            "latency_ms": processed.latency_ms,
            "error_code": processed.error_code,
        },
    )


def _schema_error(content: str) -> str | None:
    try:
        parse_raw_extraction(content)
    except SchemaError as error:
        return str(error)
    return None


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
