"""Tests for the recorder (EvalLog)."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest
from conftest import NEW_SCHEMA, columns, insert_run, make_db

from agent_eval_dashboard import EvalLog
from agent_eval_dashboard.report import load_runs

GOOD = dict(experiment="exp03", model="haiku", harness="sdk", label="vague tools",
            tools=[{"name": "get_order", "shown_name": "lookup", "description": "Gets information."},
                   {"name": "search_help", "description": "Search help."}])


def rows(db: Path, table: str) -> list[dict]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    found = [dict(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
    conn.close()
    return found


def test_t1_saves_runs_row_and_cases_row(db: Path) -> None:
    log = EvalLog(db=db, system_prompt="Be nice.", **GOOD)
    log.case("c01", "Where is my order 1003?", ["get_order"],
             [{"tool": "get_order", "args": {"order_id": "1003"}}],
             passed=True, reason="same as expected", answer="It shipped.", cost_usd=0.0021)
    log.close()

    (run,) = rows(db, "runs")
    assert re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]+", run["run_id"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", run["created_at"])
    assert run["run_id"] == log.run_id
    assert (run["experiment"], run["model"], run["harness"], run["label"]) == ("exp03", "haiku", "sdk", "vague tools")
    assert run["system_prompt"] == "Be nice."
    assert json.loads(run["tools"]) == [
        {"name": "get_order", "shown_name": "lookup", "description": "Gets information."},
        {"name": "search_help", "shown_name": "search_help", "description": "Search help."},  # filled in
    ]

    (case,) = rows(db, "cases")
    assert case["run_id"] == log.run_id
    assert case["case_id"] == "c01"
    assert case["input"] == "Where is my order 1003?"
    assert json.loads(case["expected_tools"]) == ["get_order"]
    assert json.loads(case["called"]) == [{"tool": "get_order", "args": {"order_id": "1003"}}]
    assert (case["verdict"], case["reason"]) == ("PASS", "same as expected")
    assert (case["answer"], case["cost_usd"]) == ("It shipped.", 0.0021)


def test_t1_failed_case_is_fail_and_system_prompt_is_optional(db: Path) -> None:
    log = EvalLog(db=db, **GOOD)
    log.case("c02", "q", ["get_order"], [], passed=False, reason="missing ['get_order']")
    log.close()
    assert rows(db, "runs")[0]["system_prompt"] is None
    case = rows(db, "cases")[0]
    assert case["verdict"] == "FAIL"
    assert case["answer"] is None and case["cost_usd"] is None


def test_t8_error_saves_error_row(db: Path) -> None:
    log = EvalLog(db=db, **GOOD)
    log.error("c03", "q", ["search_help"], reason="TimeoutError: no reply")
    log.close()
    case = rows(db, "cases")[0]
    assert case["verdict"] == "ERROR"
    assert case["reason"] == "TimeoutError: no reply"
    assert json.loads(case["called"]) == []


@pytest.mark.parametrize("field, bad", [
    ("experiment", ""),
    ("model", None),
    ("harness", 5),
    ("label", "   "),
    ("system_prompt", 7),
    ("tools", "get_order"),
    ("tools", [{"name": "get_order"}]),          # no description
])
def test_t5_bad_run_value_names_the_field(db: Path, field: str, bad: object) -> None:
    with pytest.raises(ValueError, match=f"'{field}'"):
        EvalLog(db=db, **{**GOOD, field: bad})


@pytest.mark.parametrize("field, kwargs", [
    ("case_id", dict(case_id="")),
    ("input_text", dict(input_text=None)),
    ("expected_tools", dict(expected_tools="get_order")),
    ("called", dict(called=[{"args": {}}])),       # no "tool"
    ("passed", dict(passed="yes")),
    ("reason", dict(reason="")),
    ("answer", dict(answer=3)),
    ("cost_usd", dict(cost_usd="cheap")),
])
def test_t5_bad_case_value_names_the_field_and_saves_nothing(db: Path, field: str, kwargs: dict) -> None:
    good = dict(case_id="c01", input_text="q", expected_tools=["get_order"],
                called=[{"tool": "get_order", "args": {}}], passed=True, reason="ok")
    log = EvalLog(db=db, **GOOD)
    with pytest.raises(ValueError, match=f"'{field}'"):
        log.case(**{**good, **kwargs})
    log.close()
    assert rows(db, "cases") == []


def test_t53_called_args_json_cannot_save_names_called_and_saves_nothing(db: Path) -> None:
    import datetime

    log = EvalLog(db=db, **GOOD)
    with pytest.raises(ValueError, match="'called'"):
        log.case("c01", "q", ["get_order"],
                 [{"tool": "get_order", "args": {"day": datetime.date.today()}}],
                 passed=True, reason="ok")
    log.close()
    assert rows(db, "cases") == []


def test_t44_case_and_error_save_tokens_turns_seconds_and_null_when_left_out(db: Path) -> None:
    log = EvalLog(db=db, **GOOD)
    log.case("c01", "q", ["get_order"], [{"tool": "get_order", "args": {}}],
             passed=True, reason="ok", tokens=2040, turns=2, seconds=3.4)
    log.case("c02", "q", ["get_order"], [{"tool": "get_order", "args": {}}],
             passed=True, reason="ok")
    log.error("c03", "q", ["get_order"], reason="TimeoutError: no reply", seconds=1.2)   # was T45
    log.close()
    with_values, without, error = rows(db, "cases")
    assert (with_values["tokens"], with_values["turns"], with_values["seconds"]) == (2040, 2, 3.4)
    assert (without["tokens"], without["turns"], without["seconds"]) == (None, None, None)
    assert (error["verdict"], error["seconds"]) == ("ERROR", 1.2)


@pytest.mark.parametrize("field, bad", [
    ("tokens", True),       # a bool is also a number in Python
    ("turns", -1),
    ("seconds", -0.5),
    ("turns", 1.5),         # must be a whole number
    ("tokens", 10.5),       # must be a whole number
])
def test_t46_bad_tokens_turns_seconds_names_the_value_and_saves_nothing(
        db: Path, field: str, bad: object) -> None:
    log = EvalLog(db=db, **GOOD)
    with pytest.raises(ValueError, match=f"'{field}'"):
        log.case("c01", "q", ["get_order"], [{"tool": "get_order", "args": {}}],
                 passed=True, reason="ok", **{field: bad})
    log.close()
    assert rows(db, "cases") == []


def test_t51_old_db_recorder_stops_and_writes_nothing(old_db: Path) -> None:
    with pytest.raises(Exception, match="old evals.db, delete it"):
        log = EvalLog(db=old_db, **GOOD)
        log.case("c01", "q", ["get_order"], [{"tool": "get_order", "args": {}}],
                 passed=True, reason="ok")
    assert rows(old_db, "runs") == []
    assert rows(old_db, "cases") == []
    conn = sqlite3.connect(old_db)
    run_columns = {r[1] for r in conn.execute("PRAGMA table_info(runs)")}
    case_columns = {r[1] for r in conn.execute("PRAGMA table_info(cases)")}
    conn.close()
    assert "batch_id" not in run_columns     # no column added to an old file
    assert "saved_at" not in case_columns


def test_t75_file_without_position_still_opens_in_saved_order_and_gets_the_column(tmp_path: Path) -> None:
    old = make_db(tmp_path / "before-position.db", NEW_SCHEMA)
    insert_run(old, "r1", results={"c02": "PASS", "c01": "PASS"})
    assert [c["case_id"] for c in load_runs(old)[0]["cases"]] == ["c02", "c01"]
    assert "position" not in columns(old, "cases")          # the page never writes

    log = EvalLog(db=old, **GOOD, case_order=["c01", "c02"])
    for case_id in ("c02", "c01"):
        log.case(case_id, "q", [], [], passed=True, reason="ok")
    log.close()
    assert "position" in columns(old, "cases")
    assert [[c["case_id"] for c in run["cases"]] for run in load_runs(old)] == [["c02", "c01"], ["c01", "c02"]]
