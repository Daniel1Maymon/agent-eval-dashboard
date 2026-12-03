"""Part 3: the command. Serves an evals SQLite file as a page, or writes it to one HTML file."""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from agent_eval_dashboard import demo, report, server


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Read the command-line words."""
    parser = argparse.ArgumentParser(
        prog="agent-eval-dashboard",
        description="Show an evals SQLite file as a page: a local server, or one HTML file with -o.",
        epilog="To see it with made-up runs first: agent-eval-dashboard demo",
    )
    parser.add_argument("db", type=Path, help="the SQLite file, for example evals.db")
    parser.add_argument("--experiment", help="show only this experiment's batches")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help="write one offline HTML file instead of starting the server")
    parser.add_argument("--no-browser", action="store_true",
                        help="start the server but do not open a browser (ignored with -o)")
    return parser.parse_args(argv)


def parse_demo_args(argv: list[str]) -> argparse.Namespace:
    """Read the words after "demo"."""
    parser = argparse.ArgumentParser(
        prog="agent-eval-dashboard demo",
        description="Fill a new SQLite file with made-up runs and show it. No agent or API key needed.",
    )
    parser.add_argument("--db", type=Path, default=None,
                        help="where to save the made-up runs (a new file; default: a temp folder)")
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
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["demo"]:
        return run_demo(parse_demo_args(argv[1:]))
    args = parse_args(argv)
    return show(args.db, args.experiment, args.output, args.no_browser)


def run_demo(args: argparse.Namespace) -> int:
    """Make the demo file, then show it like any other file."""
    db = args.db or Path(tempfile.mkdtemp(prefix="agent-eval-demo-")) / "demo.db"
    try:
        demo.fill(db)
    except FileExistsError as e:
        print(f"agent-eval-dashboard: {e}", file=sys.stderr)
        return 1
    print(f"Made-up runs saved in {db}")
    return show(db, None, args.output, args.no_browser)


def show(db: Path, experiment: str | None, output: Path | None, no_browser: bool) -> int:
    """Serve db as a page, or write it to output."""
    title = experiment or "All experiments"
    try:
        if output is None:
            server.serve(db, experiment, open_browser=not no_browser)
            return 0
        runs = report.load_runs(db, experiment)
    except (report.NoRunsFound, report.OldDatabase) as e:
        print(f"agent-eval-dashboard: {e}", file=sys.stderr)
        return 1
    page = report.render_html(report.build_page(runs, title=title, now=datetime.now(UTC)))
    output.write_text(page, encoding="utf-8")
    print(f"Wrote {output} ({len(runs)} runs)")
    return 0
