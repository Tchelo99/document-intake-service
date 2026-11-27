"""Run the samples through the pipeline and score them (PRD §4.10.14)."""

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from app.config import Settings
from app.domain.models import InvoiceStatus, RawExtraction, Source
from app.eval.compare import (
    ItemRun,
    RunSummary,
    actual_from_processed,
    compare_item,
    summarise,
)
from app.eval.langfuse_run import DATASET_NAME, run_langfuse_experiment
from app.eval.samples import AS_WRITTEN_DIR, Sample, load_as_written
from app.extraction.client import LLMCall
from app.extraction.extract import SchemaError, parse_raw_extraction
from app.extraction.record import RecordingClient
from app.pipeline import PipelineDeps, process_invoice
from app.storage.repository import EvalItem, EvalRunStart, create_eval_run, finish_eval_run

logger = logging.getLogger(__name__)
LangfuseRunStatus = Literal["recorded", "unreachable"]


@dataclass(frozen=True)
class EvalOutcome:
    run_id: UUID
    run_name: str
    mode: Literal["live", "replay"]
    settings: Settings
    summary: RunSummary
    items: list[EvalItem]
    langfuse_status: LangfuseRunStatus
    langfuse_run_url: str | None


def run_name(settings: Settings, *, replay: bool) -> str:
    name = f"{settings.llm_model}-{settings.prompt_version}-{settings.git_sha}"
    return f"{name}-replay" if replay else name


def run_eval(
    *,
    replay: bool,
    deps: PipelineDeps,
    samples: list[Sample],
    as_written_dir: Path = AS_WRITTEN_DIR,
) -> EvalOutcome:
    settings = deps.settings
    mode: Literal["live", "replay"] = "replay" if replay else "live"
    name = run_name(settings, replay=replay)
    start = EvalRunStart(
        run_name=name,
        started_at=datetime.now(UTC),
        mode=mode,
        model=settings.llm_model,
        prompt_version=settings.prompt_version,
        git_sha=settings.git_sha,
        dataset_name=DATASET_NAME,
    )
    with deps.session_factory() as session, session.begin():
        run_id = create_eval_run(session, start)

    as_written = load_as_written(as_written_dir) if as_written_dir.is_dir() else {}
    done: dict[str, EvalItem] = {}

    def evaluate(sample: Sample) -> EvalItem:
        done[sample.file] = evaluate_sample(sample, deps, run_id, as_written.get(sample.file))
        return done[sample.file]

    langfuse_status: LangfuseRunStatus = "unreachable"
    langfuse_run_url = None
    client = deps.tracer.client
    if client is not None and deps.tracer.is_reachable():
        try:
            langfuse_run_url = run_langfuse_experiment(
                client,
                samples=samples,
                settings=settings,
                run_name=name,
                mode=mode,
                evaluate=evaluate,
            )
            langfuse_status = "recorded"
        except Exception as error:
            logger.warning("langfuse_error", extra={"operation": "experiment", "error": str(error)})
    items = [done.get(sample.file) or evaluate(sample) for sample in samples]
    summary = summarise([item.run for item in items])

    with deps.session_factory() as session, session.begin():
        finish_eval_run(session, run_id, summary, items, langfuse_status, langfuse_run_url)
    deps.tracer.flush()
    return EvalOutcome(
        run_id=run_id,
        run_name=name,
        mode=mode,
        settings=settings,
        summary=summary,
        items=items,
        langfuse_status=langfuse_status,
        langfuse_run_url=langfuse_run_url,
    )


def evaluate_sample(
    sample: Sample, deps: PipelineDeps, run_id: UUID, as_written: RawExtraction | None
) -> EvalItem:
    """Process one sample as an eval record and compare it with expected.json."""
    recorder = RecordingClient(deps.llm)
    processed = process_invoice(
        sample.text,
        source=Source.EVAL,
        source_name=sample.file,
        deps=replace(deps, llm=recorder),
        eval_run_id=run_id,
    )
    raw = None if processed.status is InvoiceStatus.FAILED else final_raw(recorder.calls)
    run = ItemRun(
        comparison=compare_item(sample, actual_from_processed(processed), raw, as_written),
        invoice_id=processed.id,
        cost_usd=processed.cost_usd,
        latency_ms=processed.latency_ms,
        attempts=processed.attempts,
        schema_failures=schema_failures(recorder.calls),
    )
    return EvalItem(
        run=run, expected=sample.expected, status=processed.status, invoice=processed.invoice
    )


def final_raw(calls: list[LLMCall]) -> RawExtraction | None:
    """The extraction the pipeline used: the last call, when it parses."""
    if not calls:
        return None
    try:
        return parse_raw_extraction(calls[-1].content)
    except SchemaError:
        return None


def schema_failures(calls: list[LLMCall]) -> int:
    count = 0
    for call in calls:
        try:
            parse_raw_extraction(call.content)
        except SchemaError:
            count += 1
    return count
