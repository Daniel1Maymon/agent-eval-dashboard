"""Shared test helpers: a temp db path and a quick way to add a run."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from agent_eval_dashboard import EvalLog

TOOLS = [{"name": "get_order", "description": "Look up one order."}]


# The cases table as it was before tokens, turns and seconds (used by T51 and T61).
OLD_SCHEMA = """
CREATE TABLE runs (
    run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, experiment TEXT NOT NULL,
    model TEXT NOT NULL, harness TEXT NOT NULL, label TEXT NOT NULL,
    system_prompt TEXT, tools TEXT NOT NULL
);
CREATE TABLE cases (
    run_id TEXT NOT NULL REFERENCES runs(run_id), case_id TEXT NOT NULL,
    input TEXT NOT NULL, expected_tools TEXT NOT NULL, called TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('PASS', 'FAIL', 'ERROR')),
    reason TEXT NOT NULL, answer TEXT, cost_usd REAL
);
"""


# A file made before batch_id and saved_at, but after tokens, turns and seconds (6.1:
# "older but supported"). Built with raw SQL so it stays old once the recorder changes.
MID_SCHEMA = """
CREATE TABLE runs (
    run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, experiment TEXT NOT NULL,
    model TEXT NOT NULL, harness TEXT NOT NULL, label TEXT NOT NULL,
    system_prompt TEXT, tools TEXT NOT NULL
);
CREATE TABLE cases (
    run_id TEXT NOT NULL REFERENCES runs(run_id), case_id TEXT NOT NULL,
    input TEXT NOT NULL, expected_tools TEXT NOT NULL, called TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('PASS', 'FAIL', 'ERROR')),
    reason TEXT NOT NULL, answer TEXT, cost_usd REAL,
    tokens INTEGER, turns INTEGER, seconds REAL
);
"""

# The same, with the new columns (runs.batch_id, cases.saved_at).
NEW_SCHEMA = MID_SCHEMA.replace("tools TEXT NOT NULL\n);", "tools TEXT NOT NULL, batch_id TEXT\n);").replace(
    "seconds REAL\n);", "seconds REAL, saved_at TEXT\n);")


def make_db(path: Path, schema: str) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(schema)
    conn.close()
    return path


def insert_run(path: Path, run_id: str, *, created_at: str = "2026-12-01T10:00:00Z",
               experiment: str = "exp-a", model: str = "haiku", harness: str = "sdk",
               label: str = "clear", results: dict[str, str] | None = None,
               batch_id: str | None = None, saved_at: str | None = None) -> None:
    """Insert one run and its cases with raw SQL. batch_id / saved_at are written only when given,
    so this works on MID_SCHEMA files too."""
    conn = sqlite3.connect(path)
    run_cols = ["run_id", "created_at", "experiment", "model", "harness", "label", "system_prompt", "tools"]
    run_vals = [run_id, created_at, experiment, model, harness, label, None, json.dumps(TOOLS)]
    if batch_id is not None:
        run_cols.append("batch_id")
        run_vals.append(batch_id)
    conn.execute(f"INSERT INTO runs ({', '.join(run_cols)}) VALUES ({', '.join('?' * len(run_cols))})",
                 run_vals)
    for case_id, verdict in (results or {"c01": "PASS"}).items():
        cols = ["run_id", "case_id", "input", "expected_tools", "called", "verdict", "reason"]
        vals = [run_id, case_id, f"question {case_id}", '["get_order"]',
                '[{"tool": "get_order", "args": {}}]' if verdict != "ERROR" else "[]", verdict, "checked"]
        if saved_at is not None:
            cols.append("saved_at")
            vals.append(saved_at)
        conn.execute(f"INSERT INTO cases ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
    conn.commit()
    conn.close()


def columns(path: Path, table: str) -> set[str]:
    conn = sqlite3.connect(path)
    found = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    conn.close()
    return found


def page_data(page: str) -> dict:
    """The data dict embedded in a rendered page (the same split as T17)."""
    from importlib import resources

    from agent_eval_dashboard.report import PLACEHOLDER

    template = resources.files("agent_eval_dashboard").joinpath("template.html").read_text(encoding="utf-8")
    before, after = template.split(PLACEHOLDER)
    assert page.startswith(before) and page.endswith(after), "page is not the template with data put in"
    return json.loads(page[len(before):len(page) - len(after)])


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "evals.db"


@pytest.fixture
def old_db(db: Path) -> Path:
    """The temp db path, holding an old evals.db (no tokens, turns, seconds) with no rows."""
    conn = sqlite3.connect(db)
    conn.executescript(OLD_SCHEMA)
    conn.close()
    return db


@pytest.fixture
def add_run(db: Path) -> Callable[..., str]:
    """Add one run to the temp db. results maps case id to "PASS", "FAIL" or "ERROR".

    stats (optional) maps case id to extra values, for example
    {"tokens": 2040, "turns": 2, "seconds": 3.4}. ERROR cases use only "seconds".
    """

    def _add(
        results: dict[str, str],
        model: str = "haiku",
        label: str = "clear",
        experiment: str = "exp-a",
        harness: str = "sdk",
        cost: float | None = None,
        tools: list[dict] | None = None,
        system_prompt: str | None = None,
        inputs: dict[str, str] | None = None,
        answer: str = "an answer",
        stats: dict[str, dict] | None = None,
        batch: str | None = None,
    ) -> str:
        extra_args = {} if batch is None else {"batch": batch}   # only when given: older EvalLogs lack it
        log = EvalLog(db=db, experiment=experiment, model=model, harness=harness,
                      label=label, tools=tools or TOOLS, system_prompt=system_prompt, **extra_args)
        for case_id, verdict in results.items():
            question = (inputs or {}).get(case_id, f"question {case_id}")
            extra = (stats or {}).get(case_id, {})
            if verdict == "ERROR":
                log.error(case_id, question, ["get_order"], reason="network down",
                          **{k: v for k, v in extra.items() if k == "seconds"})
            else:
                log.case(case_id, question, ["get_order"],
                         [{"tool": "get_order", "args": {"order_id": "1"}}],
                         passed=verdict == "PASS", reason="checked",
                         answer=answer, cost_usd=cost, **extra)
        log.close()
        return log.run_id

    return _add
