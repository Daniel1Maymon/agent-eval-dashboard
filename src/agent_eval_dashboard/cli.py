"""Part 3: the command. Serves an evals SQLite file as a page, or writes it to one HTML file."""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from agent_eval_dashboard import report, server


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Read the command-line words."""
    parser = argparse.ArgumentParser(
        prog="agent-eval-dashboard",
        description="Show an evals SQLite file as a page: a local server, or one HTML file with -o.",
    )
    parser.add_argument("db", type=Path, help="the SQLite file, for example evals.db")
    parser.add_argument("--experiment", help="show only this experiment's batches")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help="write one offline HTML file instead of starting the server")
    parser.add_argument("--no-browser", action="store_true",
                        help="start the server but do not open a browser (ignored with -o)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """The command starts here.

    Returns:
        0 when the page was written or the server was stopped with Ctrl+C,
        1 when there are no runs to show or the file is too old.
    """
    args = parse_args(argv)
    title = args.experiment or "All experiments"
    try:
        if args.output is None:
            server.serve(args.db, args.experiment, open_browser=not args.no_browser)
            return 0
        runs = report.load_runs(args.db, args.experiment)
    except (report.NoRunsFound, report.OldDatabase) as e:
        print(f"agent-eval-dashboard: {e}", file=sys.stderr)
        return 1
    page = report.render_html(report.build_page(runs, title=title, now=datetime.now(UTC)))
    args.output.write_text(page, encoding="utf-8")
    print(f"Wrote {args.output} ({len(runs)} runs)")
    return 0
