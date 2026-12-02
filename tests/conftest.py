"""Shared test helpers: a temp db path and a quick way to add a run."""

from __future__ import annotations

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
    ) -> str:
        log = EvalLog(db=db, experiment=experiment, model=model, harness=harness,
                      label=label, tools=tools or TOOLS, system_prompt=system_prompt)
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
