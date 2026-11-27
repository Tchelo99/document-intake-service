"""The eval as a Langfuse dataset run (PRD §3.4.5, §4.10.14, D-015)."""

from collections.abc import Callable
from pathlib import Path

from langfuse import Evaluation, Langfuse
from langfuse.api import DatasetItem, NotFoundError
from langfuse.experiment import ExperimentItemResult, LocalExperimentItem

from app.config import Settings
from app.eval.compare import EXPECTED_CAUSES, SCORED_FIELDS, RunSummary, summarise
from app.eval.samples import Sample
from app.storage.repository import EvalItem

DATASET_NAME = "invoice-samples-v0.1"
DATASET_DESCRIPTION = "The 10 sample invoices of the Cognivra practical test (samples_v0.1)."

TRAPS: dict[str, list[str]] = {
    "invoice_01.txt": ["table_layout"],
    "invoice_02.txt": ["numbered_list", "currency_symbol_dollar", "month_name_date", "zero_tax"],
    "invoice_03.txt": ["french_number_format", "currency_symbol_DA", "numeric_date_day_first"],
    "invoice_04.txt": ["totals_off_by_100"],
    "invoice_05.txt": ["negative_discount_line", "month_name_date"],
    "invoice_06.txt": ["one_line_invoice", "currency_symbol_SR"],
    "invoice_07.txt": ["invalid_date"],
    "invoice_08.txt": ["one_line_invoice", "currency_symbol_euro", "dotted_date", "zero_tax"],
    "invoice_09.txt": ["missing_invoice_number"],
    "invoice_10.txt": ["currency_symbol_US$", "month_name_date"],
}


def item_id(file: str) -> str:
    return f"{DATASET_NAME}-{Path(file).stem}"


def dataset_item_input(sample: Sample) -> dict[str, str]:
    return {"file": sample.file, "text": sample.text}


def dataset_item_expected(sample: Sample) -> dict[str, object]:
    expected: dict[str, object] = sample.expected.model_dump(mode="json")
    reason = sample.expected.rejection_reason
    expected["expected_causes"] = sorted(EXPECTED_CAUSES[reason]) if reason else []
    return expected


def item_evaluations(item: EvalItem) -> list[Evaluation]:
    run = item.run
    comparison = run.comparison
    comments = {
        miss.field: f"expected {miss.expected}, actual {miss.actual} ({miss.stage})"
        for miss in comparison.misses
    }
    evaluations = [
        _boolean(name, comparison.field_scores[name], comments.get(name)) for name in SCORED_FIELDS
    ]
    evaluations.append(_boolean("exact_match", comparison.exact_match))
    if comparison.cause_match is not None:
        evaluations.append(_boolean("cause_match", comparison.cause_match))
    evaluations += [
        _boolean("false_accept", comparison.false_accept),
        _boolean("false_reject", comparison.false_reject),
        Evaluation(name="cost_usd", value=float(run.cost_usd), data_type="NUMERIC"),
        Evaluation(name="latency_ms", value=run.latency_ms, data_type="NUMERIC"),
    ]
    return evaluations


def run_evaluations(summary: RunSummary) -> list[Evaluation]:
    items = summary.items or 1
    values: dict[str, float] = {
        f"accuracy_{name}": summary.field_correct[name] / items for name in SCORED_FIELDS
    }
    values["exact_match_rate"] = summary.exact_matches / items
    values["false_accepts"] = summary.false_accepts
    values["false_rejects"] = summary.false_rejects
    values["cause_match_rate"] = summary.cause_matches / (summary.cause_total or 1)
    values["cost_mean_usd"] = float(summary.cost_mean_usd)
    values["latency_p50_ms"] = summary.latency_p50_ms
    return [
        Evaluation(name=name, value=value, data_type="NUMERIC") for name, value in values.items()
    ]


def run_metadata(settings: Settings, mode: str) -> dict[str, str]:
    return {
        "model": settings.llm_model,
        "prompt_version": settings.prompt_version,
        "git_sha": settings.git_sha,
        "mode": mode,
        "price_input_cache_hit_per_mtok": str(settings.llm_price_input_cache_hit_per_mtok),
        "price_input_cache_miss_per_mtok": str(settings.llm_price_input_cache_miss_per_mtok),
        "price_output_per_mtok": str(settings.llm_price_output_per_mtok),
    }


def run_url(settings: Settings, dataset_id: str, dataset_run_id: str | None) -> str | None:
    """Same path the SDK builds, on the browser-facing LANGFUSE_UI_URL (D-015)."""
    if not settings.langfuse_project_id:
        return None
    base = f"{settings.langfuse_ui_url.rstrip('/')}/project/{settings.langfuse_project_id}"
    dataset_page = f"{base}/datasets/{dataset_id}"
    return f"{dataset_page}/runs/{dataset_run_id}" if dataset_run_id else dataset_page


def run_langfuse_experiment(
    client: Langfuse,
    *,
    samples: list[Sample],
    settings: Settings,
    run_name: str,
    mode: str,
    evaluate: Callable[[Sample], EvalItem],
) -> str | None:
    """Upsert the dataset and run every sample as an experiment item; return the run URL."""
    _upsert_dataset(client, samples)
    dataset = client.get_dataset(DATASET_NAME)
    by_file = {sample.file: sample for sample in samples}
    items: dict[str, EvalItem] = {}

    def task(*, item: LocalExperimentItem | DatasetItem, **kwargs: object) -> dict[str, str]:
        file = _input_file(item.get("input") if isinstance(item, dict) else item.input)
        result = evaluate(by_file[file])
        items[file] = result
        return {"status": result.status.value, "invoice_id": str(result.run.invoice_id)}

    def evaluator(*, input: object, **kwargs: object) -> list[Evaluation]:
        return item_evaluations(items[_input_file(input)])

    def run_evaluator(
        *, item_results: list[ExperimentItemResult], **kwargs: object
    ) -> list[Evaluation]:
        return run_evaluations(summarise([item.run for item in items.values()]))

    result = dataset.run_experiment(
        name=run_name,
        run_name=run_name,
        description=f"Eval run {run_name}",
        task=task,
        evaluators=[evaluator],
        run_evaluators=[run_evaluator],
        max_concurrency=1,
        metadata=run_metadata(settings, mode),
    )
    return run_url(settings, dataset.id, result.dataset_run_id)


def _upsert_dataset(client: Langfuse, samples: list[Sample]) -> None:
    try:
        client.get_dataset(DATASET_NAME, fetch_items_page_size=1)
    except NotFoundError:
        client.create_dataset(
            name=DATASET_NAME, description=DATASET_DESCRIPTION, metadata={"samples": "v0.1"}
        )
    for sample in samples:
        client.create_dataset_item(
            dataset_name=DATASET_NAME,
            id=item_id(sample.file),
            input=dataset_item_input(sample),
            expected_output=dataset_item_expected(sample),
            metadata={"traps": TRAPS.get(sample.file, [])},
        )


def _input_file(value: object) -> str:
    if isinstance(value, dict) and isinstance(value.get("file"), str):
        return str(value["file"])
    raise ValueError("dataset item input has no file")


def _boolean(name: str, value: bool, comment: str | None = None) -> Evaluation:
    return Evaluation(name=name, value=1 if value else 0, comment=comment, data_type="BOOLEAN")
