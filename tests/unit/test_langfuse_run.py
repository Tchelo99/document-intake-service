from dataclasses import replace
from decimal import Decimal
from uuid import UUID

import httpx
from pydantic import SecretStr

from app.config import Settings
from app.domain.models import InvoiceStatus
from app.eval.compare import SCORED_FIELDS, actual_from_processed, compare_item, summarise
from app.eval.langfuse_run import (
    TRAPS,
    dataset_item_expected,
    dataset_item_input,
    item_evaluations,
    item_id,
    run_evaluations,
    run_metadata,
    run_url,
)
from app.observability.tracing import LangfuseHealthProbe, Tracer
from tests.unit.test_eval_runner import settings as make_settings
from tests.unit.test_eval_storage import SAMPLES, eval_item
from tests.unit.test_repository import processed


def with_langfuse(**changes: object) -> Settings:
    values: dict[str, object] = {
        "langfuse_host": "http://langfuse.test",
        "langfuse_public_key": "pk-test",
        "langfuse_secret_key": SecretStr("sk-test"),
        "langfuse_ui_url": "http://localhost:3001/",
        "langfuse_project_id": "proj-1",
    }
    values.update(changes)
    return make_settings("abc1234").model_copy(update=values)


def probe(status_code: int) -> LangfuseHealthProbe:
    transport = httpx.MockTransport(lambda request: httpx.Response(status_code))
    return LangfuseHealthProbe("http://langfuse.test", transport=transport)


def test_item_id_carries_the_dataset_name() -> None:
    assert item_id("invoice_01.txt") == "invoice-samples-v0.1-invoice_01"


def test_every_sample_has_traps() -> None:
    assert sorted(TRAPS) == sorted(SAMPLES)


def test_dataset_item_payloads() -> None:
    sample = SAMPLES["invoice_04.txt"]

    assert dataset_item_input(sample) == {"file": "invoice_04.txt", "text": sample.text}
    expected = dataset_item_expected(sample)
    assert expected["status"] == "rejected"
    assert expected["expected_causes"] == ["totals_mismatch"]
    assert dataset_item_expected(SAMPLES["invoice_01.txt"])["expected_causes"] == []


def test_item_evaluations_for_a_rejected_invoice() -> None:
    evaluations = item_evaluations(eval_item(SAMPLES["invoice_04.txt"], UUID(int=4)))

    by_name = {evaluation.name: evaluation for evaluation in evaluations}
    assert list(by_name) == [
        *SCORED_FIELDS,
        "exact_match",
        "cause_match",
        "false_accept",
        "false_reject",
        "cost_usd",
        "latency_ms",
    ]
    assert by_name["total"].value == 1
    assert by_name["total"].data_type == "BOOLEAN"
    assert by_name["cause_match"].value == 1
    assert by_name["false_accept"].value == 0
    assert by_name["cost_usd"].value == 0.0003
    assert by_name["cost_usd"].data_type == "NUMERIC"


def test_accepted_invoice_has_no_cause_score() -> None:
    names = [e.name for e in item_evaluations(eval_item(SAMPLES["invoice_01.txt"], UUID(int=1)))]

    assert "cause_match" not in names


def test_a_miss_is_commented() -> None:
    item = eval_item(SAMPLES["invoice_04.txt"], UUID(int=4))
    record = processed(status=InvoiceStatus.ACCEPTED, invoice=item.invoice, rejection_reasons=[])
    comparison = compare_item(SAMPLES["invoice_04.txt"], actual_from_processed(record), None, None)
    wrong = replace(
        item, run=replace(item.run, comparison=comparison), status=InvoiceStatus.ACCEPTED
    )

    by_name = {evaluation.name: evaluation for evaluation in item_evaluations(wrong)}

    assert by_name["status"].value == 0
    assert by_name["status"].comment == "expected rejected, actual accepted (unknown)"
    assert by_name["false_accept"].value == 1


def test_run_evaluations_from_the_summary() -> None:
    items = [eval_item(sample, UUID(int=i)) for i, sample in enumerate(SAMPLES.values())]

    values = {e.name: e.value for e in run_evaluations(summarise([i.run for i in items]))}

    assert values["accuracy_total"] == 1.0
    assert values["exact_match_rate"] == 1.0
    assert values["false_accepts"] == 0
    assert values["cause_match_rate"] == 1.0
    assert values["cost_mean_usd"] == float(Decimal("0.0003"))
    assert values["latency_p50_ms"] == 1000
    assert len(values) == len(SCORED_FIELDS) + 6


def test_run_url_uses_the_ui_address() -> None:
    settings = with_langfuse()

    assert run_url(settings, "ds-1", "run-1") == (
        "http://localhost:3001/project/proj-1/datasets/ds-1/runs/run-1"
    )
    assert run_url(settings, "ds-1", None) == "http://localhost:3001/project/proj-1/datasets/ds-1"
    assert run_url(with_langfuse(langfuse_project_id=""), "ds-1", "run-1") is None


def test_run_metadata_is_all_strings() -> None:
    metadata = run_metadata(with_langfuse(), "live")

    assert metadata["mode"] == "live"
    assert metadata["git_sha"] == "abc1234"
    assert metadata["price_output_per_mtok"] == "1.2"
    assert all(isinstance(value, str) for value in metadata.values())


def test_tracer_without_keys_has_no_client() -> None:
    tracer = Tracer(make_settings("abc1234"), probe=probe(200))

    assert tracer.client is None
    assert not tracer.is_reachable()


def test_tracer_is_reachable_only_when_the_health_check_passes() -> None:
    assert Tracer(with_langfuse(), probe=probe(200)).is_reachable()
    assert not Tracer(with_langfuse(), probe=probe(503)).is_reachable()
