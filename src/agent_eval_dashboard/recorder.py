"""Part 1: the recorder. Saves each run and each case into one SQLite file."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id        TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL,
    experiment    TEXT NOT NULL,
    model         TEXT NOT NULL,
    harness       TEXT NOT NULL,
    label         TEXT NOT NULL,
    system_prompt TEXT,
    tools         TEXT NOT NULL,
    batch_id      TEXT
);
CREATE TABLE IF NOT EXISTS cases (
    run_id         TEXT NOT NULL REFERENCES runs(run_id),
    case_id        TEXT NOT NULL,
    input          TEXT NOT NULL,
    expected_tools TEXT NOT NULL,
    called         TEXT NOT NULL,
    verdict        TEXT NOT NULL CHECK (verdict IN ('PASS', 'FAIL', 'ERROR')),
    reason         TEXT NOT NULL,
    answer         TEXT,
    cost_usd       REAL,
    tokens         INTEGER,
    turns          INTEGER,
    seconds        REAL,
    saved_at       TEXT,
    position       INTEGER
);
"""

CASE_COLUMNS = ("run_id, case_id, input, expected_tools, called, verdict, reason, "
                "answer, cost_usd, tokens, turns, seconds, saved_at, position")

STAMP = "%Y-%m-%dT%H:%M:%SZ"   # every time in the file: UTC, to the second


def new_id() -> str:
    """A new run or batch id, for example 20261202-171230-91e186."""
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]


class OldDatabase(Exception):
    """The file was made before tokens, turns and seconds. There is no migration."""


def is_old_db(conn: sqlite3.Connection) -> bool:
    """True when the cases table exists but has no tokens, turns or seconds columns."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(cases)")}
    return bool(columns) and not {"tokens", "turns", "seconds"} <= columns


class EvalLog:
    """One run: create it, call case() or error() once per case, then close()."""

    def __init__(self, db: str | Path, experiment: str, model: str, harness: str,
                 label: str, tools: list[dict], system_prompt: str | None = None,
                 batch: str | None = None, case_order: list[str] | None = None) -> None:
        """batch: runs with the same text show as one entry in the run list. Without it,
        this run is a batch of its own.
        case_order: every case_id, in the order the page shows them. Without it, the page shows
        the cases in the order they were saved."""
        for name, value in (("experiment", experiment), ("model", model),
                            ("harness", harness), ("label", label)):
            _need_text(name, value)
        if system_prompt is not None:
            _need_text("system_prompt", system_prompt)
        if batch is not None:
            _need_text("batch", batch)
        clean_tools = _clean_tools(tools)

        now = datetime.now(UTC)
        self.run_id = new_id()
        self._positions = {case_id: n for n, case_id in enumerate(case_order or [], start=1)}
        self.batch_id = batch if batch is not None else new_id()
        self._conn = sqlite3.connect(db)
        try:
            self._conn.executescript(SCHEMA)
            if is_old_db(self._conn):
                raise OldDatabase(f"old evals.db, delete it ({db})")
            _add_missing_columns(self._conn)
            self._conn.execute(
                "INSERT INTO runs (run_id, created_at, experiment, model, harness, label, system_prompt,"
                " tools, batch_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.run_id, now.strftime(STAMP), experiment, model,
                 harness, label, system_prompt, json.dumps(clean_tools), self.batch_id),
            )
            self._conn.commit()
        except BaseException:
            self._conn.close()   # no open connection is left behind when the run can't start
            raise

    def case(self, case_id: str, input_text: str, expected_tools: list[str], called: list[dict],
             *, passed: bool, reason: str, answer: str | None = None,
             cost_usd: float | None = None, tokens: int | None = None, turns: int | None = None,
             seconds: float | None = None) -> None:
        """Save one judged case. You decide passed; the recorder only stores it."""
        if not isinstance(passed, bool):
            raise ValueError(f"'passed' must be True or False, got {passed!r}")
        if not isinstance(called, list) or not all(
            isinstance(c, dict) and isinstance(c.get("tool"), str) and c["tool"] for c in called
        ):
            raise ValueError(f"'called' must be a list of {{'tool': ..., 'args': ...}}, got {called!r}")
        try:
            json.dumps(called, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            raise ValueError(f"'called' args must be saveable as JSON, got {called!r} ({e})") from e
        if answer is not None and not isinstance(answer, str):
            raise ValueError(f"'answer' must be text or None, got {answer!r}")
        if cost_usd is not None and (isinstance(cost_usd, bool) or not isinstance(cost_usd, int | float)):
            raise ValueError(f"'cost_usd' must be a number or None, got {cost_usd!r}")
        _need_count("tokens", tokens)
        _need_count("turns", turns)
        self._save(case_id, input_text, expected_tools, called,
                   "PASS" if passed else "FAIL", reason, answer, cost_usd, tokens, turns, seconds)

    def error(self, case_id: str, input_text: str, expected_tools: list[str], *, reason: str,
              seconds: float | None = None) -> None:
        """Save a case that crashed. It is left out of the pass rate."""
        self._save(case_id, input_text, expected_tools, [], "ERROR", reason, None, None, None, None, seconds)

    def discard(self) -> None:
        """Delete this run and its cases. run_eval uses it when a bug in the developer's code stops a run."""
        self._conn.execute("DELETE FROM cases WHERE run_id = ?", (self.run_id,))
        self._conn.execute("DELETE FROM runs WHERE run_id = ?", (self.run_id,))
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def _save(self, case_id: str, input_text: str, expected_tools: list[str], called: list[dict],
              verdict: str, reason: str, answer: str | None, cost_usd: float | None,
              tokens: int | None, turns: int | None, seconds: float | None) -> None:
        if seconds is not None and (isinstance(seconds, bool) or not isinstance(seconds, int | float)
                                    or seconds < 0):
            raise ValueError(f"'seconds' must be a number of 0 or more, or None, got {seconds!r}")
        _need_text("case_id", case_id)
        _need_text("input_text", input_text)
        _need_text("reason", reason)
        if not isinstance(expected_tools, list) or not all(isinstance(t, str) and t for t in expected_tools):
            raise ValueError(f"'expected_tools' must be a list of tool names, got {expected_tools!r}")
        self._conn.execute(
            f"INSERT INTO cases ({CASE_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.run_id, case_id, input_text, json.dumps(expected_tools),
             json.dumps(called, ensure_ascii=False), verdict, reason, answer, cost_usd,
             tokens, turns, seconds, datetime.now(UTC).strftime(STAMP),
             self._positions.get(case_id)),
        )
        self._conn.commit()


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    """A file made before batch_id, saved_at and position is still supported: add the columns.
    Old rows keep NULL there. Only the recorder does this; the page maker never writes."""
    for table, column, kind in (("runs", "batch_id", "TEXT"), ("cases", "saved_at", "TEXT"),
                                ("cases", "position", "INTEGER")):
        if column not in {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
            except sqlite3.OperationalError as e:
                # Another recorder added it between our check and here: that is fine.
                if "duplicate column name" not in str(e):
                    raise
    conn.commit()


def _need_text(name: str, value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"'{name}' is required and must be non-empty text, got {value!r}")


def _need_count(name: str, value: Any) -> None:
    """tokens and turns: a whole number of 0 or more, or None. A bool is not a number here."""
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        raise ValueError(f"'{name}' must be a whole number of 0 or more, or None, got {value!r}")


def _clean_tools(tools: Any) -> list[dict]:
    """Check the tools list and fill shown_name with name when it is missing."""
    if not isinstance(tools, list):
        raise ValueError(f"'tools' must be a list of {{'name', 'description'}}, got {tools!r}")
    clean = []
    for t in tools:
        if not (isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"]
                and isinstance(t.get("description"), str)):
            raise ValueError(f"'tools' item needs 'name' and 'description', got {t!r}")
        clean.append({"name": t["name"], "shown_name": t.get("shown_name") or t["name"],
                      "description": t["description"]})
    return clean
