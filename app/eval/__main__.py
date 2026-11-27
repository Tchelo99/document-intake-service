"""python -m app.eval [--replay]: run the 10 samples and print the report."""

import argparse
import sys
from dataclasses import replace

from rich.console import Console

from app.dependencies import get_pipeline_deps
from app.eval.runner import EvalOutcome, run_eval
from app.eval.samples import load_samples
from app.extraction.replay import ReplayClient
from app.storage.db import database_is_reachable, get_engine


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.eval")
    parser.add_argument(
        "--replay",
        action="store_true",
        help="answer from tests/fixtures/llm_responses instead of calling the LLM API",
    )
    args = parser.parse_args(argv)
    console = Console()

    try:
        samples = load_samples()
    except (OSError, ValueError) as error:
        console.print(f"Cannot load the samples: {error}", markup=False)
        return 1
    deps = get_pipeline_deps()
    if not database_is_reachable(get_engine(deps.settings.database_url)):
        console.print("The database is unreachable.", markup=False)
        return 1
    if args.replay:
        deps = replace(deps, llm=ReplayClient())

    print_summary(console, run_eval(replay=args.replay, deps=deps, samples=samples))
    return 0


def print_summary(console: Console, outcome: EvalOutcome) -> None:
    summary = outcome.summary
    console.print(f"Run {outcome.run_name} ({outcome.mode})", markup=False)
    console.print(
        f"Exact match {summary.exact_matches}/{summary.items}, "
        f"false accepts {summary.false_accepts}, false rejects {summary.false_rejects}, "
        f"cost {summary.cost_total_usd:.6f} USD",
        markup=False,
    )


if __name__ == "__main__":
    sys.exit(main())
