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
    tools         TEXT NOT NULL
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
    cost_usd       REAL
);
"""


class EvalLog:
    """One run: create it, call case() or error() once per case, then close()."""

    def __init__(self, db: str | Path, experiment: str, model: str, harness: str,
                 label: str, tools: list[dict], system_prompt: str | None = None) -> None:
        for name, value in (("experiment", experiment), ("model", model),
                            ("harness", harness), ("label", label)):
            _need_text(name, value)
        if system_prompt is not None:
            _need_text("system_prompt", system_prompt)
        clean_tools = _clean_tools(tools)

        now = datetime.now(UTC)
        self.run_id = now.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self._conn = sqlite3.connect(db)
        self._conn.executescript(SCHEMA)
        self._conn.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (self.run_id, now.strftime("%Y-%m-%dT%H:%M:%SZ"), experiment, model,
             harness, label, system_prompt, json.dumps(clean_tools)),
        )
        self._conn.commit()

    def case(self, case_id: str, input_text: str, expected_tools: list[str], called: list[dict],
             *, passed: bool, reason: str, answer: str | None = None,
             cost_usd: float | None = None) -> None:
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
        self._save(case_id, input_text, expected_tools, called,
                   "PASS" if passed else "FAIL", reason, answer, cost_usd)

    def error(self, case_id: str, input_text: str, expected_tools: list[str], *, reason: str) -> None:
        """Save a case that crashed. It is left out of the pass rate."""
        self._save(case_id, input_text, expected_tools, [], "ERROR", reason, None, None)

    def close(self) -> None:
        self._conn.close()

    def _save(self, case_id: str, input_text: str, expected_tools: list[str], called: list[dict],
              verdict: str, reason: str, answer: str | None, cost_usd: float | None) -> None:
        _need_text("case_id", case_id)
        _need_text("input_text", input_text)
        _need_text("reason", reason)
        if not isinstance(expected_tools, list) or not all(isinstance(t, str) and t for t in expected_tools):
            raise ValueError(f"'expected_tools' must be a list of tool names, got {expected_tools!r}")
        self._conn.execute(
            "INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.run_id, case_id, input_text, json.dumps(expected_tools),
             json.dumps(called, ensure_ascii=False), verdict, reason, answer, cost_usd),
        )
        self._conn.commit()


def _need_text(name: str, value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"'{name}' is required and must be non-empty text, got {value!r}")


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
