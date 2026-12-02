"""Part 2: the command. Turns an evals SQLite file into one HTML page."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agent_eval_dashboard import report


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Read the command-line words."""
    parser = argparse.ArgumentParser(
        prog="agent-eval-dashboard",
        description="Turn an evals SQLite file into one HTML page.",
    )
    parser.add_argument("db", type=Path, help="the SQLite file, for example evals.db")
    parser.add_argument("--experiment", help="show only this experiment's runs")
    parser.add_argument("-o", "--output", type=Path, default=Path("report.html"))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """The command starts here.

    Returns:
        0 when the page was written, 1 when there are no runs to show or the file is too old.
    """
    args = parse_args(argv)
    try:
        runs = report.load_runs(args.db, args.experiment)
    except (report.NoRunsFound, report.OldDatabase) as e:
        print(f"agent-eval-dashboard: {e}", file=sys.stderr)
        return 1
    page = report.render_html(report.build_report(runs, title=args.experiment or "All experiments"))
    args.output.write_text(page, encoding="utf-8")
    print(f"Wrote {args.output} ({len(runs)} runs)")
    return 0
