"""The printed eval report (PRD §3.4.4, §4.10.14); rich colours it and honours NO_COLOR."""

from rich.console import Console
from rich.table import Table
from rich.text import Text

from app.eval.compare import SCORED_FIELDS
from app.eval.runner import EvalOutcome

FIELD_TARGET = 9
UNREACHABLE_WARNING = "Langfuse unreachable: run not recorded in Langfuse"


def render_report(console: Console, outcome: EvalOutcome) -> None:
    _header(console, outcome)
    _accuracy(console, outcome)
    _decisions(console, outcome)
    _cost_and_latency(console, outcome)
    _misses(console, outcome)
    if outcome.langfuse_status == "recorded" and outcome.langfuse_run_url:
        console.print(Text(f"Langfuse run: {outcome.langfuse_run_url}"))


def _header(console: Console, outcome: EvalOutcome) -> None:
    settings = outcome.settings
    console.rule(Text(f"Eval run {outcome.run_name}", style="bold"))
    console.print(
        Text(
            f"mode {outcome.mode} · model {settings.llm_model} · prompt {settings.prompt_version}"
            f" · git {settings.git_sha}"
        )
    )
    if outcome.langfuse_status == "recorded":
        console.print(Text("Langfuse: recorded", style="green"))
    else:
        console.print(Text(UNREACHABLE_WARNING, style="yellow"))


def _accuracy(console: Console, outcome: EvalOutcome) -> None:
    summary = outcome.summary
    table = Table(title="Accuracy per field", title_justify="left")
    table.add_column("Field")
    table.add_column("Correct", justify="right")
    table.add_column("Percent", justify="right")
    table.add_column("Target", justify="center")
    for name in SCORED_FIELDS:
        correct = summary.field_correct[name]
        met = correct >= FIELD_TARGET * summary.items / 10
        table.add_row(
            name,
            f"{correct}/{summary.items}",
            _percent(correct, summary.items),
            Text("✓", style="green") if met else Text("✗", style="red"),
        )
    console.print(table)


def _decisions(console: Console, outcome: EvalOutcome) -> None:
    summary = outcome.summary
    table = Table(title="Decisions", title_justify="left", show_header=False)
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    exact = summary.exact_matches
    table.add_row(
        "Document exact match", f"{exact}/{summary.items} ({_percent(exact, summary.items)})"
    )
    status = summary.field_correct["status"]
    table.add_row("Status accuracy", f"{status}/{summary.items}")
    table.add_row(
        "False accepts",
        Text(str(summary.false_accepts), style="bold red" if summary.false_accepts else ""),
    )
    table.add_row("False rejects", str(summary.false_rejects))
    table.add_row("Rejection cause match", f"{summary.cause_matches}/{summary.cause_total}")
    console.print(table)


def _cost_and_latency(console: Console, outcome: EvalOutcome) -> None:
    summary = outcome.summary
    table = Table(title="Cost and latency", title_justify="left", show_header=False)
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    table.add_row("Cost per document (mean)", f"{summary.cost_mean_usd:.6f} USD")
    table.add_row("Cost total", f"{summary.cost_total_usd:.6f} USD")
    table.add_row("Prices", "peak prices, upper bound")
    table.add_row("Latency p50", f"{summary.latency_p50_ms} ms")
    table.add_row("Latency max", f"{summary.latency_max_ms} ms")
    table.add_row("JSON-schema failures", str(summary.schema_failures))
    table.add_row("Repair retries", str(summary.repair_retries))
    table.add_row("Extraction failures", str(summary.extraction_failures))
    console.print(table)


def _misses(console: Console, outcome: EvalOutcome) -> None:
    misses = [
        (item.run.comparison.file, miss)
        for item in outcome.items
        for miss in item.run.comparison.misses
    ]
    if not misses:
        console.print(Text("Misses: No misses.", style="green"))
        return
    table = Table(title="Misses", title_justify="left")
    for column in ("File", "Field", "Expected", "Actual", "Stage"):
        table.add_column(column)
    for file, miss in misses:
        table.add_row(file, miss.field, miss.expected, miss.actual, miss.stage)
    console.print(table)


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "n/a"
