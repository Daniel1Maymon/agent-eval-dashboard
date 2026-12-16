"""Part 3: read the runs from the SQLite file, group them into batches and setups, make the page."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

from agent_eval_dashboard.recorder import STAMP, OldDatabase, is_old_db


class NoRunsFound(Exception):
    """The file or the experiment has no runs."""


class UnfinishedSave(NoRunsFound):
    """A writer stopped mid-save and left a hot journal; a read-only open can't roll it back."""


def load_runs(db_path: str | Path, experiment: str | None = None) -> list[dict]:
    """Read every run (with its cases) from the file, oldest first.

    Raises:
        NoRunsFound: the file is missing, is not an eval database, has no tables,
            or has no matching runs.
        UnfinishedSave: (a NoRunsFound) a save was interrupted and left a hot journal.
        OldDatabase: the file was made before tokens, turns and seconds.
    """
    path = Path(db_path)
    where = f"for {experiment}" if experiment else f"in {path.name}"
    if not path.is_file():
        raise NoRunsFound(f"no runs found {where} (file not found: {path})")
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        if is_old_db(conn):
            raise OldDatabase(f"old evals.db, delete it ({path})")
        # Every run first: old rows are grouped into batches BEFORE the experiment filter (6.1).
        runs = _with_batches([dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY rowid")])
        if experiment:
            runs = [run for run in runs if run["experiment"] == experiment]
        cases_by_run: dict[str, list[dict]] = {run["run_id"]: [] for run in runs}
        for c in conn.execute("SELECT * FROM cases ORDER BY rowid"):   # one query, grouped here
            if c["run_id"] in cases_by_run:
                cases_by_run[c["run_id"]].append(
                    {"saved_at": None, "position": None, **dict(c), "expected_tools": json.loads(c["expected_tools"]),
                     "called": json.loads(c["called"])})
        for run in runs:
            run["tools"] = json.loads(run["tools"])
            run["cases"] = sorted(cases_by_run[run["run_id"]], key=_place)
    except sqlite3.OperationalError as e:  # for example: no such table
        journal = path.with_name(path.name + "-journal")
        if "readonly" in str(e) or (journal.is_file() and journal.stat().st_size > 0):
            raise UnfinishedSave(
                f"can't read {path.name}: it looks like a save was interrupted (a -journal file is"
                " next to it). Open it once with sqlite3 or run the eval again to recover."
            ) from e
        raise NoRunsFound(f"no runs found {where} ({e})") from e
    except sqlite3.DatabaseError as e:  # for example: the file is not SQLite at all
        raise NoRunsFound(f"no runs found {where}: {path.name} is not an eval database ({e})") from e
    finally:
        conn.close()
    if not runs:
        raise NoRunsFound(f"no runs found {where}")
    return runs


def _place(case: dict) -> float:
    """Where the case stands in the developer's list. A row without a position keeps its saved order."""
    return float("inf") if case["position"] is None else case["position"]


def _with_batches(runs: list[dict]) -> list[dict]:
    """Give every run its batch id in "batch". Runs must be in rowid order and unfiltered.

    A run with a batch_id uses it. Old runs (NULL batch_id, or a file without the column) that sit
    next to each other with the same experiment + label + harness form one batch, with the id
    "legacy-<run_id of its first run>". Anything else in between ends that batch.
    """
    previous: dict | None = None
    for run in runs:
        run.setdefault("batch_id", None)
        same = ("experiment", "label", "harness")
        if run["batch_id"] is not None:
            run["batch"] = run["batch_id"]
        elif (previous is not None and previous["batch_id"] is None
              and all(previous[k] == run[k] for k in same)):
            run["batch"] = previous["batch"]
        else:
            run["batch"] = f"legacy-{run['run_id']}"
        previous = run
    return runs


def _parse_stamp(text: str) -> datetime:
    """A time saved by the recorder ("2026-12-02T17:12:30Z"), as an aware UTC datetime."""
    return datetime.strptime(text, STAMP).replace(tzinfo=UTC)


def when_text(created_at: str) -> str:
    """The batch time in the local time of this computer, for example "Dec 2, 17:12"."""
    local = _parse_stamp(created_at).astimezone()
    return f"{local:%b} {local.day}, {local:%H:%M}"


def ago_text(saved: datetime, now: datetime) -> str:
    """For example "last case saved 4 min ago". Whole numbers, rounded down."""
    seconds = max(0, int((now - saved).total_seconds()))
    if seconds < 60:
        amount = f"{seconds} s"
    elif seconds < 3600:
        amount = f"{seconds // 60} min"
    elif seconds < 86400:
        amount = f"{seconds // 3600} h"
    else:
        amount = f"{seconds // 86400} d"
    return f"last case saved {amount} ago"


def build_page(runs: list[dict], title: str, now: datetime) -> dict:
    """The page data: one build_report() per batch, newest batch first.

    runs come from load_runs (each run has its batch id in "batch"). now is an aware datetime,
    used for the "last case saved ... ago" text.
    """
    groups: dict[str, list[dict]] = {}
    for run in runs:   # rowid order, so a batch's place is the rowid of its first run
        groups.setdefault(run["batch"], []).append(run)
    batches = [_batch(batch_id, batch_runs, title, now) for batch_id, batch_runs in groups.items()]
    batches.reverse()   # newest first
    return {"title": title, "show_experiment": len({run["experiment"] for run in runs}) > 1,
            "batches": batches}


def _batch(batch_id: str, runs: list[dict], title: str, now: datetime) -> dict:
    """One entry in the run list, with the dashboard data of its own runs only."""
    report = build_report(runs, title=title)
    labels = list(dict.fromkeys(run["label"] for run in runs))
    experiments = list(dict.fromkeys(run["experiment"] for run in runs))
    # In the list a setup is named by its model, unless the batch mixes labels or experiments.
    short = len(labels) == 1 and len(experiments) == 1
    saved = [_parse_stamp(c["saved_at"] or run["created_at"]) for run in runs for c in run["cases"]]
    newest = max(saved) if saved else max(_parse_stamp(run["created_at"]) for run in runs)
    return {
        "id": batch_id,
        "experiment": " / ".join(experiments),
        "when": when_text(runs[0]["created_at"]),
        "label": " / ".join(labels),
        "models": [{"name": s["model"] if short else s["name"], "passed": s["passed"], "judged": s["judged"]}
                   for s in report["setups"]],
        "repeats": max(s["runs"] for s in report["setups"]),
        "cases": len({c["case_id"] for run in runs for c in run["cases"]}),
        "last_saved": ago_text(newest, now),
        "report": report,
    }


def cell_word(verdicts: list[str]) -> str:
    """The word in one grid cell. ERROR runs are not counted as runs."""
    judged = [v for v in verdicts if v != "ERROR"]
    if not verdicts:
        return ""
    if not judged:
        return "ERROR"
    if len(judged) == 1:
        return judged[0]
    passes = judged.count("PASS")
    if passes == len(judged):
        return "STABLE"
    if passes == 0:
        return "ALWAYS FAILS"
    return "FLAKY"


def _average(rows: list[dict], key: str) -> float | None:
    """The average of one value over the rows that recorded it, or None."""
    values = [r[key] for r in rows if r[key] is not None]
    return sum(values) / len(values) if values else None


def cell_stats(judged: list[dict]) -> str:
    """The averages line under a cell word, for example "2.0k tok · 1.5 turns · 3.5 s".

    Only the parts that were recorded show. ERROR rows must already be left out.
    """
    parts = []
    tokens = _average(judged, "tokens")
    if tokens is not None:
        n = round(tokens)
        parts.append(f"{n} tok" if n < 1000 else f"{n / 1000:.1f}k tok")
    turns = _average(judged, "turns")
    if turns is not None:
        parts.append(f"{turns:.1f} turns")
    seconds = _average(judged, "seconds")
    if seconds is not None:
        parts.append(f"{seconds:.1f} s")
    return " · ".join(parts)


def build_report(runs: list[dict], title: str) -> dict:
    """Group runs by setup (experiment + model + label) and work out everything the page shows.

    A row is experiment + case id, so 2 experiments that both have "c01" never mix.
    """
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for run in runs:
        groups.setdefault((run["experiment"], run["model"], run["label"]), []).append(run)

    show_experiment = len({run["experiment"] for run in runs}) > 1
    setups = [_setup(experiment, model, label, setup_runs, show_experiment)
              for (experiment, model, label), setup_runs in groups.items()]

    # Every (experiment, case id), in first-seen order, with every input it was given.
    seen: dict[tuple[str, str], dict] = {}
    for run in runs:
        for c in run["cases"]:
            entry = seen.setdefault((run["experiment"], c["case_id"]), {"inputs": set()})
            entry["inputs"].add(c["input"])
            entry["latest"] = c

    cases = []
    for (experiment, case_id), entry in seen.items():
        cells = []
        for (setup_experiment, _, _), setup_runs in groups.items():
            results = [
                {"run_no": n, "verdict": c["verdict"], "reason": c["reason"], "called": c["called"],
                 "answer": c["answer"], "cost_usd": c["cost_usd"],
                 "tokens": c["tokens"], "turns": c["turns"], "seconds": c["seconds"]}
                for n, run in enumerate(setup_runs, start=1)
                for c in run["cases"] if c["case_id"] == case_id
            ] if setup_experiment == experiment else []
            verdicts = [r["verdict"] for r in results]
            cells.append({"word": cell_word(verdicts), "passed": verdicts.count("PASS"),
                          "judged": len([v for v in verdicts if v != "ERROR"]),
                          "errors": verdicts.count("ERROR"), "results": results,
                          "stats": cell_stats([r for r in results if r["verdict"] != "ERROR"])})
        cases.append({"experiment": experiment, "case_id": case_id, "input": entry["latest"]["input"],
                      "expected_tools": entry["latest"]["expected_tools"],
                      "input_changed": len(entry["inputs"]) > 1, "cells": cells})

    first = setups[0]
    same = all((s["tools"], s["system_prompt"]) == (first["tools"], first["system_prompt"]) for s in setups)
    return {"title": title, "same_inputs": same, "setups": setups, "cases": cases}


def _setup(experiment: str, model: str, label: str, setup_runs: list[dict], show_experiment: bool) -> dict:
    """One column: its name, pass rate, cost, tokens and time.

    Cost per run = the sum of recorded costs / the number of runs that recorded a cost.
    Tokens per run works the same way. Both tokens and time leave out ERROR rows.
    """
    all_cases = [c for run in setup_runs for c in run["cases"]]
    judged = [c for c in all_cases if c["verdict"] != "ERROR"]
    costs = [c["cost_usd"] for c in all_cases if c["cost_usd"] is not None]
    total = sum(costs) if costs else None
    costed_runs = sum(any(c["cost_usd"] is not None for c in run["cases"]) for run in setup_runs)
    tokens = [c["tokens"] for c in judged if c["tokens"] is not None]
    token_runs = sum(any(c["tokens"] is not None and c["verdict"] != "ERROR" for c in run["cases"])
                     for run in setup_runs)
    latest = setup_runs[-1]
    name = f"{model} · {label}"
    return {
        "name": f"{experiment} · {name}" if show_experiment else name,
        "experiment": experiment, "model": model, "label": label,
        "harness": " / ".join(sorted({run["harness"] for run in setup_runs})),
        "runs": len(setup_runs),
        "passed": sum(c["verdict"] == "PASS" for c in judged), "judged": len(judged),
        "cost_total": total, "cost_per_run": None if total is None else total / costed_runs,
        "tokens_per_run": sum(tokens) / token_runs if tokens else None,
        "avg_seconds": _average(judged, "seconds"),
        "system_prompt": latest["system_prompt"], "tools": latest["tools"],
    }


PLACEHOLDER = "/*__REPORT_DATA__*/null"


def render_html(report: dict) -> str:
    """Put the report data inside the page template. The result is one self-contained file."""
    template = resources.files("agent_eval_dashboard").joinpath("template.html").read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise RuntimeError("template.html has no data placeholder")
    # Escape every "<" so no user text can end or confuse the <script> block
    # (for example "</script>" or "<!--<script>"). The data stays valid JSON and JS.
    data = json.dumps(report, ensure_ascii=False).replace("<", "\\u003c")
    return template.replace(PLACEHOLDER, data)
