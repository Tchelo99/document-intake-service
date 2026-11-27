import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.domain.models import InvoiceStatus, RawExtraction

SAMPLES_DIR = Path("data/samples")
AS_WRITTEN_DIR = Path("tests/fixtures/as_written")


class ExpectedLineItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class ExpectedInvoice(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    file: str
    status: InvoiceStatus
    rejection_reason: str | None
    supplier_name: str | None
    invoice_number: str | None
    invoice_date: date | None
    currency: str | None
    total: Decimal | None
    tax_amount: Decimal | None
    line_items: list[ExpectedLineItem]


@dataclass(frozen=True)
class Sample:
    file: str
    text: str
    expected: ExpectedInvoice


def load_samples(samples_dir: Path = SAMPLES_DIR) -> list[Sample]:
    """Read expected.json (floats as Decimal) and each invoice text; never writes."""
    entries = json.loads(
        (samples_dir / "expected.json").read_text(encoding="utf-8"), parse_float=Decimal
    )
    samples = []
    for entry in entries:
        expected = ExpectedInvoice.model_validate(entry)
        text = (samples_dir / "invoices" / expected.file).read_text(encoding="utf-8")
        samples.append(Sample(file=expected.file, text=text, expected=expected))
    return sorted(samples, key=lambda sample: sample.file)


def load_as_written(fixtures_dir: Path = AS_WRITTEN_DIR) -> dict[str, RawExtraction]:
    """Hand-written perfect transcriptions, keyed by sample file (invoice_01.json -> .txt)."""
    return {
        f"{path.stem}.txt": RawExtraction.model_validate(
            json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
        )
        for path in sorted(fixtures_dir.glob("invoice_*.json"))
    }
