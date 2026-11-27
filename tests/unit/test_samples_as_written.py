from pathlib import Path

import pytest

from app.domain.models import InvoiceStatus
from app.eval.compare import ActualInvoice, ItemComparison, compare_item, reason_key
from app.eval.samples import Sample, load_as_written, load_samples
from app.normalise.invoice import normalise_invoice
from app.validation.validate import validate

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = load_samples(ROOT / "data" / "samples")
AS_WRITTEN = load_as_written(ROOT / "tests" / "fixtures" / "as_written")


def run_code_side(sample: Sample) -> tuple[ItemComparison, int]:
    raw = AS_WRITTEN[sample.file]
    invoice, normalise_warnings = normalise_invoice(raw)
    outcome = validate(invoice, normalise_warnings)
    actual = ActualInvoice(
        status=outcome.status,
        invoice=invoice,
        reason_keys=frozenset(reason_key(issue) for issue in outcome.rejection_reasons),
    )
    return compare_item(sample, actual, raw, raw), len(outcome.warnings)


def test_one_fixture_per_sample() -> None:
    assert sorted(AS_WRITTEN) == [sample.file for sample in SAMPLES]


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda sample: sample.file)
def test_as_written_fixture_scores_every_field(sample: Sample) -> None:
    comparison, warning_count = run_code_side(sample)

    assert comparison.misses == []
    assert comparison.exact_match
    assert not comparison.false_accept
    assert not comparison.false_reject
    assert warning_count == 0
    if sample.expected.status == InvoiceStatus.REJECTED:
        assert comparison.cause_match is True
