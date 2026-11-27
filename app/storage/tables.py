from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CHAR, ForeignKey, Numeric, SmallInteger, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JsonList = list[dict[str, object]]


class Base(DeclarativeBase):
    """Mirrors db/init.sql; the ORM never creates tables."""


class EvalRunRow(Base):
    __tablename__ = "eval_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_name: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    mode: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    git_sha: Mapped[str] = mapped_column(Text)
    dataset_name: Mapped[str] = mapped_column(Text)
    field_accuracy: Mapped[dict[str, dict[str, int]]] = mapped_column(JSONB, default=dict)
    exact_match_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    false_accepts: Mapped[int] = mapped_column(default=0)
    false_rejects: Mapped[int] = mapped_column(default=0)
    cause_matches: Mapped[int] = mapped_column(default=0)
    cause_total: Mapped[int] = mapped_column(default=0)
    cost_total_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    cost_mean_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    latency_p50_ms: Mapped[int | None]
    latency_max_ms: Mapped[int | None]
    schema_failures: Mapped[int] = mapped_column(default=0)
    repair_retries: Mapped[int] = mapped_column(default=0)
    extraction_failures: Mapped[int] = mapped_column(default=0)
    langfuse_status: Mapped[str] = mapped_column(Text)
    langfuse_run_url: Mapped[str | None] = mapped_column(Text)

    results: Mapped[list["EvalResultRow"]] = relationship(
        back_populates="run", order_by="EvalResultRow.file", cascade="all, delete-orphan"
    )


class InvoiceRow(Base):
    __tablename__ = "invoices"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime]
    source: Mapped[str] = mapped_column(Text)
    source_name: Mapped[str | None] = mapped_column(Text)
    eval_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("eval_runs.id", ondelete="SET NULL")
    )
    raw_text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(CHAR(64))
    status: Mapped[str] = mapped_column(Text)
    supplier_name: Mapped[str | None] = mapped_column(Text)
    invoice_number: Mapped[str | None] = mapped_column(Text)
    invoice_date: Mapped[date | None]
    invoice_date_raw: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str | None] = mapped_column(CHAR(3))
    currency_raw: Mapped[str | None] = mapped_column(Text)
    total: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    rejection_reasons: Mapped[JsonList] = mapped_column(JSONB, default=list)
    warnings: Mapped[JsonList] = mapped_column(JSONB, default=list)
    checks: Mapped[JsonList] = mapped_column(JSONB, default=list)
    raw_llm_outputs: Mapped[JsonList] = mapped_column(JSONB, default=list)
    error_code: Mapped[str | None] = mapped_column(Text)
    extraction_error: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    model_returned: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)
    input_cache_hit_tokens: Mapped[int] = mapped_column(default=0)
    input_cache_miss_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    latency_ms: Mapped[int]
    llm_latency_ms: Mapped[int] = mapped_column(default=0)
    langfuse_trace_id: Mapped[str | None] = mapped_column(Text)

    line_items: Mapped[list["LineItemRow"]] = relationship(
        back_populates="invoice", order_by="LineItemRow.position", cascade="all, delete-orphan"
    )


class LineItemRow(Base):
    __tablename__ = "line_items"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    invoice_id: Mapped[UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger)
    description: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))

    invoice: Mapped[InvoiceRow] = relationship(back_populates="line_items")


class EvalResultRow(Base):
    __tablename__ = "eval_results"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    eval_run_id: Mapped[UUID] = mapped_column(ForeignKey("eval_runs.id", ondelete="CASCADE"))
    file: Mapped[str] = mapped_column(Text)
    invoice_id: Mapped[UUID | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"))
    expected: Mapped[dict[str, object]] = mapped_column(JSONB)
    actual: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    field_scores: Mapped[dict[str, bool]] = mapped_column(JSONB)
    exact_match: Mapped[bool]
    cause_match: Mapped[bool | None]
    misses: Mapped[JsonList] = mapped_column(JSONB, default=list)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    latency_ms: Mapped[int | None]

    run: Mapped[EvalRunRow] = relationship(back_populates="results")
