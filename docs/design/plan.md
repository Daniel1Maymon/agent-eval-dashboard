# agent-eval-dashboard: Implementation Plan

## Overview (for the human)

7 tasks. Each one ends with green tests.

1. **Package skeleton:** the `uv` project and the `agent-eval-dashboard` command. Tests: T0.
2. **Recorder:** `EvalLog` saves runs and cases into `evals.db`. It refuses bad values. Tests: T1, T5, T8.
3. **Report reader:** reads `evals.db`, groups runs by setup, works out the cell words, pass rate, cost and warnings. Tests: T2, T3, T4, T6, T9, T10, T11, T12, T13, T15, T16.
4. **Page + command:** one HTML file with the data inside it, made by `agent-eval-dashboard evals.db -o report.html`. Tests: T6, T7, T9, T14.
5. **README:** the 4 steps, with a snippet that runs as it is. Test: run the snippet by hand.
6. **Exp 03 uses it:** `EvalLog` replaces the JSONL logs; `--model` takes several models; `--repeat N`; a crash becomes an ERROR row. Tests: E1 to E5, plus the old judge and tool tests.
7. **Final look:** fake-agent runs into a scratch db, open the page, click around. No new tests.

T1 to T7 are the 7 tests in design section 10. The rest are extras, listed under "Test IDs".

Nothing is committed without your OK.

The detailed steps below are for the builder agents.

---

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task by task. Steps use checkboxes (`- [ ]`) for tracking.

**Goal:** a tiny Python library that saves agent test results in one SQLite file and turns them into one HTML page. Then Exp 03 uses it.

**Architecture:**
- `recorder.py` writes rows (`EvalLog`).
- `report.py` reads rows and does **all** the logic (setups, cell words, pass rate, cost, warnings).
- `template.html` only draws what `report.py` gives it. No logic in JavaScript, so every rule has a plain pytest test.

**Tech stack:** Python 3.13, standard library only (`sqlite3`, `json`, `argparse`, `importlib.resources`), `uv`, `pytest`.

Design: `agent-eval-dashboard/docs/design/design.md`. Read it once before Task 1.

---

## Global constraints

- Standard library only in the package. `dependencies = []`.
- `pytest` is a dev dependency only.
- Python: `requires-python = ">=3.13,<3.14"` (same as Exp 03).
- Console script name: `agent-eval-dashboard`.
- Tables `runs` and `cases`: exactly the columns in design section 6.
- `verdict` is only `PASS`, `FAIL` or `ERROR`.
- Tool names in `expected_tools` and `called` are always **real** names.
- The page is one file. No server, no internet, no external `<script src>` or `<link>`.
- The page only shows facts code can decide. Nothing grades answer text.
- Nothing from design section 11 ("Not now"). No tokens, turns or time.
- **Commits:** the user's rules say never commit without approval. Every "Checkpoint" step means: stop, show the diff, commit only if the user says so.

---

## Words used in this plan

- **Lib folder:** `agent-eval-dashboard`
- **Exp 03 folder:** `experiment-03-tool-choice`
- **Setup:** model + label. Example: `haiku · clear`.
- **Judged run:** a run of one case that is PASS or FAIL (not ERROR).

---

## Test IDs (map to design section 10)

Section 10 tests, one ID each:

- **T1** Recorder saves a correct `runs` row and a correct `cases` row. (Task 2)
- **T2** Same model with 2 labels gives 2 columns, not 2 repeats. (Task 3)
- **T3** Cell words STABLE, FLAKY, ALWAYS FAILS, PASS, FAIL. (Task 3)
- **T4** An ERROR run is left out of the pass rate. (Task 3)
- **T5** Bad value: the recorder raises an error that names the value. (Task 2)
- **T6** `--experiment` shows only that experiment's runs. (Task 3 + Task 4)
- **T7** End to end: small test db gives an HTML page with case ids and setup names. (Task 4)

Extra tests, not in section 10 but required by other design sections:

- **T0** Console script `agent-eval-dashboard --help` works. (Task 1, design §12)
- **T8** `log.error(...)` saves an ERROR row. (Task 2, design §4 step 2b)
- **T9** No runs gives "no runs found for X". (Task 3 + Task 4, design §7)
- **T10** Same case id, different input: warning flag. (Task 3, design §7)
- **T11** Cost per run, and "not recorded" when no cost. (Task 3, design §8.2)
- **T12** Same tools + prompt in every setup: shown once. (Task 3, design §8.3)
- **T13** All runs of a cell are ERROR: cell says ERROR (grey). (Task 3, design §8.1)
- **T14** An answer with `</script>` does not break the page. (Task 4, design §8)
- **T15** Missing db file: "no runs found", and no empty file is created. (Task 3, design §7)
- **T16** Panel data lists every setup × run with called, verdict, cost; the cell counts its ERROR runs (for the "+1 error" line). (Task 3, design §8.1 + §8.3)

Exp 03 tests (design §9):

- **E1** Honest fake run writes 1 run with 10 PASS cases to the db.
- **E2** Wrong fake run: only the `get_order` cases pass.
- **E3** Vague run saves both tool names; `called` uses real names.
- **E4** A crashing case is saved as ERROR and the run goes on.
- **E5** `--model a b --repeat 2` saves 4 runs.

---

## File map

Lib folder (all new):

- `pyproject.toml`: package, console script, dev deps.
- `.gitignore`: venv, caches, `*.db`, `report.html`.
- `README.md`: the 4 steps.
- `src/agent_eval_dashboard/__init__.py`: exports `EvalLog`.
- `src/agent_eval_dashboard/recorder.py`: `EvalLog`.
- `src/agent_eval_dashboard/report.py`: `load_runs`, `cell_word`, `build_report`, `render_html`, `NoRunsFound`.
- `src/agent_eval_dashboard/cli.py`: `main(argv) -> int`.
- `src/agent_eval_dashboard/template.html`: the page.
- `tests/conftest.py`: `db` and `add_run` fixtures.
- `tests/test_recorder.py`, `tests/test_report.py`, `tests/test_cli.py`.

Exp 03 folder (changed):

- `pyproject.toml`: adds the library as a path dependency.
- `experiment.py`: `EvalLog` instead of JSONL; `--db`, `--model` (many), `--repeat`.
- `tests/test_agent.py`: 3 run tests rewritten to read sqlite; 2 new tests.
- `README.md`, `.gitignore`.
- `agent.py` and `fixtures/` do **not** change.

---

## Shared names (every task uses these exact names)

```python
# recorder.py
class EvalLog:
    run_id: str
    def __init__(self, db: str | Path, experiment: str, model: str, harness: str,
                 label: str, tools: list[dict], system_prompt: str | None = None) -> None
    def case(self, case_id: str, input_text: str, expected_tools: list[str], called: list[dict],
             *, passed: bool, reason: str, answer: str | None = None,
             cost_usd: float | None = None) -> None
    def error(self, case_id: str, input_text: str, expected_tools: list[str], *, reason: str) -> None
    def close(self) -> None

# report.py
class NoRunsFound(Exception)
def load_runs(db_path: str | Path, experiment: str | None = None) -> list[dict]
def cell_word(verdicts: list[str]) -> str
def build_report(runs: list[dict], title: str) -> dict
def render_html(report: dict) -> str

# cli.py
def main(argv: list[str] | None = None) -> int
```

The report dict (what `build_report` returns and the page reads):

```python
{
  "title": "exp03-tool-choice",
  "same_inputs": True,               # every setup saw the same tools + system prompt
  "setups": [{
      "name": "claude-haiku-5-5 · clear tools",
      "model": "claude-haiku-5-5", "label": "clear tools",
      "harness": "claude-agent-sdk",  # several harnesses joined with " / "
      "runs": 3, "passed": 27, "judged": 30,
      "cost_per_run": 0.021, "cost_total": 0.063,   # both None = "not recorded"
      "system_prompt": "You are...", "tools": [{"name", "shown_name", "description"}],
  }],
  "cases": [{
      "case_id": "c01", "input": "Where is my order 1003?",
      "expected_tools": ["get_order"], "input_changed": False,
      "cells": [{                     # one per setup, same order as "setups"
          "word": "STABLE", "passed": 3, "judged": 3, "errors": 0,
          "results": [{"run_no": 1, "verdict": "PASS", "reason": "...",
                       "called": [{"tool": "get_order", "args": {"order_id": "1003"}}],
                       "answer": "...", "cost_usd": 0.002}],
      }],
  }],
}
```

---

### Task 1: Package skeleton

**Why:** later tasks need a package that installs, imports and has the `agent-eval-dashboard` command.

**Files:**
- Create: `agent-eval-dashboard/pyproject.toml`
- Create: `agent-eval-dashboard/.gitignore`
- Create: `agent-eval-dashboard/README.md` (one line for now; Task 5 fills it)
- Create: `agent-eval-dashboard/src/agent_eval_dashboard/__init__.py`
- Create: `agent-eval-dashboard/src/agent_eval_dashboard/cli.py` (argument parsing only)
- Create: `agent-eval-dashboard/tests/test_cli.py`

**Interfaces:**
- Produces: `cli.main(argv) -> int` with arguments `db`, `--experiment`, `-o/--output`. Task 4 fills in the body.

- [ ] **Step 1: Write the config files**

`pyproject.toml`:

```toml
[project]
name = "agent-eval-dashboard"
version = "0.1.0"
description = "Turn agent eval results into one HTML page that compares models."
readme = "README.md"
requires-python = ">=3.13,<3.14"
dependencies = []

[project.scripts]
agent-eval-dashboard = "agent_eval_dashboard.cli:main"

[build-system]
requires = ["uv_build>=0.10,<0.11"]
build-backend = "uv_build"

[dependency-groups]
dev = ["pytest"]
```

`.gitignore`:

```
.venv/
__pycache__/
.pytest_cache/
uv.lock
dist/
*.db
report.html
```

`README.md`:

```markdown
# agent-eval-dashboard

Turns agent test results into one HTML page. See `docs/design/design.md`.
```

`src/agent_eval_dashboard/__init__.py` (empty for now, Task 2 adds the export):

```python
"""agent-eval-dashboard: save agent test results, then see them on one page."""
```

- [ ] **Step 2: Write the failing test (T0)**

`tests/test_cli.py`:

```python
"""Tests for the command line."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_t0_console_script_help() -> None:
    script = Path(sys.executable).parent / "agent-eval-dashboard"
    result = subprocess.run([str(script), "--help"], capture_output=True, text=True)
    assert result.returncode == 0
    assert "--experiment" in result.stdout
```

- [ ] **Step 3: Run it and see it fail**

Run: `cd agent-eval-dashboard && uv sync && uv run pytest tests/test_cli.py -v`
Expected: FAIL (`cli.py` does not exist, so the script cannot start).

- [ ] **Step 4: Write `cli.py` (parsing only)**

```python
"""Part 2: the command. Turns an evals SQLite file into one HTML page."""

from __future__ import annotations

import argparse
from pathlib import Path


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
    """The command starts here. Task 4 adds the real work."""
    parse_args(argv)
    return 0
```

- [ ] **Step 5: Run it and see it pass**

Run: `cd agent-eval-dashboard && uv run pytest tests/test_cli.py -v`
Expected: `test_t0_console_script_help PASSED`

- [ ] **Step 6: Checkpoint** (commit only if the user says so): `Add agent-eval-dashboard package skeleton`

---

### Task 2: The recorder (`EvalLog`)

**Why:** this is the only part a developer touches. Bad data must be stopped here, before it gets into the file.

**Files:**
- Create: `agent-eval-dashboard/src/agent_eval_dashboard/recorder.py`
- Modify: `agent-eval-dashboard/src/agent_eval_dashboard/__init__.py`
- Create: `agent-eval-dashboard/tests/conftest.py`
- Create: `agent-eval-dashboard/tests/test_recorder.py`

**Interfaces:**
- Produces: `EvalLog` (signature in "Shared names"). The `add_run` fixture, used by Tasks 3 and 4.

**Rules to remember:**
- The `runs` row is written in `__init__`.
- Each case is committed at once. Why: a killed run keeps the cases it finished.
- There is no `verdict` argument. `passed=True` gives `PASS`, `passed=False` gives `FAIL`, `log.error` gives `ERROR`. So the design's "verdict `"OK"`" check becomes "`passed` must be a real `True`/`False`".
- `shown_name` is filled with `name` when left out.
- Every error is a `ValueError` whose message starts with the field name in quotes, for example `'model' ...`.

- [ ] **Step 1: Write the shared fixtures**

`tests/conftest.py`:

```python
"""Shared test helpers: a temp db path and a quick way to add a run."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from agent_eval_dashboard import EvalLog

TOOLS = [{"name": "get_order", "description": "Look up one order."}]


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "evals.db"


@pytest.fixture
def add_run(db: Path) -> Callable[..., str]:
    """Add one run to the temp db. results maps case id to "PASS", "FAIL" or "ERROR"."""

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
    ) -> str:
        log = EvalLog(db=db, experiment=experiment, model=model, harness=harness,
                      label=label, tools=tools or TOOLS, system_prompt=system_prompt)
        for case_id, verdict in results.items():
            question = (inputs or {}).get(case_id, f"question {case_id}")
            if verdict == "ERROR":
                log.error(case_id, question, ["get_order"], reason="network down")
            else:
                log.case(case_id, question, ["get_order"],
                         [{"tool": "get_order", "args": {"order_id": "1"}}],
                         passed=verdict == "PASS", reason="checked",
                         answer=answer, cost_usd=cost)
        log.close()
        return log.run_id

    return _add
```

- [ ] **Step 2: Write the failing tests (T1, T5, T8)**

`tests/test_recorder.py`:

```python
"""Tests for the recorder (EvalLog)."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest

from agent_eval_dashboard import EvalLog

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
```

- [ ] **Step 3: Run and see them fail**

Run: `cd agent-eval-dashboard && uv run pytest tests/test_recorder.py -v`
Expected: FAIL with `ImportError: cannot import name 'EvalLog'`.

- [ ] **Step 4: Write `recorder.py`**

```python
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
```

`__init__.py`:

```python
"""agent-eval-dashboard: save agent test results, then see them on one page."""

from agent_eval_dashboard.recorder import EvalLog

__all__ = ["EvalLog"]
```

- [ ] **Step 5: Run and see them pass**

Run: `cd agent-eval-dashboard && uv run pytest -v`
Expected: all `test_t0`, `test_t1`, `test_t5`, `test_t8` tests PASS.

- [ ] **Step 6: Checkpoint** (commit only if the user says so): `Add EvalLog recorder`

---

### Task 3: The report reader and grouping (`report.py`)

**Why:** every rule the page shows is decided here, in Python, so plain pytest tests can check each one.

**Files:**
- Create: `agent-eval-dashboard/src/agent_eval_dashboard/report.py`
- Create: `agent-eval-dashboard/tests/test_report.py`

**Interfaces:**
- Consumes: the `runs`/`cases` tables from Task 2, the `db` and `add_run` fixtures.
- Produces: `NoRunsFound`, `load_runs`, `cell_word`, `build_report` (see "Shared names"). `render_html` comes in Task 4.

**Rules to remember:**
- Setup = `(model, label)`. Harness is only shown in the header.
- Runs are read in insert order (`ORDER BY rowid`).
- `cell_word` counts **judged** runs only (ERROR left out):
  - 0 runs at all → `""` (the page shows `—`)
  - only ERROR runs → `ERROR`
  - 1 judged → `PASS` or `FAIL`
  - several judged → `STABLE` / `FLAKY` / `ALWAYS FAILS`
- Cost per run = sum of recorded costs / number of runs in that setup. Both are `None` when no case in the setup has a cost.
- A case's shown input is the **latest** one. `input_changed` is True when runs saw different inputs.
- `same_inputs` is True when every setup has the same `tools` and `system_prompt` (latest run of each setup).
- The db is opened **read-only**. Why: a plain `sqlite3.connect` on a typo path quietly creates an empty file.
- Example of the error message: `no runs found for exp03-tool-choice` (with a filter) or `no runs found in evals.db` (without).

- [ ] **Step 1: Write the failing tests (T2, T3, T4, T6, T9, T10, T11, T12, T13, T15)**

`tests/test_report.py`:

```python
"""Tests for reading the db and grouping it into a report."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_eval_dashboard.report import NoRunsFound, build_report, cell_word, load_runs


def report(db: Path, experiment: str | None = None) -> dict:
    return build_report(load_runs(db, experiment), title="t")


def test_t2_same_model_two_labels_gives_two_setups(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, model="haiku", label="clear")
    add_run({"c01": "FAIL"}, model="haiku", label="vague")
    names = [s["name"] for s in report(db)["setups"]]
    assert names == ["haiku · clear", "haiku · vague"]


def test_t2_same_setup_twice_gives_one_setup_with_two_runs(db: Path, add_run) -> None:
    add_run({"c01": "PASS"})
    add_run({"c01": "PASS"})
    (setup,) = report(db)["setups"]
    assert setup["runs"] == 2


@pytest.mark.parametrize("verdicts, word", [
    (["PASS"], "PASS"),
    (["FAIL"], "FAIL"),
    (["PASS", "PASS", "PASS"], "STABLE"),
    (["PASS", "FAIL", "PASS"], "FLAKY"),
    (["FAIL", "FAIL"], "ALWAYS FAILS"),
])
def test_t3_cell_word(verdicts: list[str], word: str) -> None:
    assert cell_word(verdicts) == word


def test_t3_cell_words_land_on_the_right_case(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "PASS", "c03": "FAIL"})
    add_run({"c01": "PASS", "c02": "FAIL", "c03": "FAIL"})
    words = {c["case_id"]: c["cells"][0]["word"] for c in report(db)["cases"]}
    assert words == {"c01": "STABLE", "c02": "FLAKY", "c03": "ALWAYS FAILS"}


@pytest.mark.parametrize("verdicts, word", [
    (["ERROR", "ERROR"], "ERROR"),
    (["PASS", "ERROR"], "PASS"),        # 1 judged run
    (["PASS", "PASS", "ERROR"], "STABLE"),
    ([], ""),
])
def test_t13_error_runs_do_not_count_as_runs(verdicts: list[str], word: str) -> None:
    assert cell_word(verdicts) == word


def test_t4_error_left_out_of_pass_rate(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "ERROR", "c03": "FAIL"})
    (setup,) = report(db)["setups"]
    assert (setup["passed"], setup["judged"]) == (1, 2)


def test_t6_experiment_filter(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a", model="haiku")
    add_run({"c01": "PASS"}, experiment="exp-b", model="opus")
    assert [r["model"] for r in load_runs(db, "exp-a")] == ["haiku"]
    assert [r["model"] for r in load_runs(db)] == ["haiku", "opus"]


def test_t9_no_runs_for_experiment(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a")
    with pytest.raises(NoRunsFound, match="no runs found for exp-z"):
        load_runs(db, "exp-z")


def test_t15_missing_file_is_no_runs_and_is_not_created(tmp_path: Path) -> None:
    missing = tmp_path / "nope.db"
    with pytest.raises(NoRunsFound, match="no runs found"):
        load_runs(missing, "exp-a")
    assert not missing.exists()


def test_t10_changed_input_is_flagged(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "PASS"}, inputs={"c01": "Where is order 1003?"})
    add_run({"c01": "PASS", "c02": "PASS"}, inputs={"c01": "Where is order 1004?"})
    cases = {c["case_id"]: c for c in report(db)["cases"]}
    assert cases["c01"]["input_changed"] is True
    assert cases["c01"]["input"] == "Where is order 1004?"   # latest
    assert cases["c02"]["input_changed"] is False


def test_t11_cost_per_run_and_not_recorded(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "PASS"}, label="paid", cost=0.01)
    add_run({"c01": "PASS", "c02": "PASS"}, label="paid", cost=0.01)
    add_run({"c01": "PASS"}, label="free", cost=None)
    paid, free = report(db)["setups"]
    assert paid["cost_total"] == pytest.approx(0.04)
    assert paid["cost_per_run"] == pytest.approx(0.02)
    assert free["cost_total"] is None and free["cost_per_run"] is None


def test_t12_same_inputs_flag(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, label="a")
    add_run({"c01": "PASS"}, label="b")
    assert report(db)["same_inputs"] is True
    add_run({"c01": "PASS"}, label="c",
            tools=[{"name": "get_order", "shown_name": "lookup", "description": "Gets information."}])
    assert report(db)["same_inputs"] is False


def test_t16_results_list_every_run_with_details(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, cost=0.002)
    add_run({"c01": "ERROR"})
    (cell,) = report(db)["cases"][0]["cells"]
    assert [r["run_no"] for r in cell["results"]] == [1, 2]
    assert [r["verdict"] for r in cell["results"]] == ["PASS", "ERROR"]
    assert cell["results"][0]["called"] == [{"tool": "get_order", "args": {"order_id": "1"}}]
    assert cell["results"][0]["cost_usd"] == 0.002
    assert (cell["passed"], cell["judged"], cell["errors"]) == (1, 1, 1)   # page shows "+1 error"
```

- [ ] **Step 2: Run and see them fail**

Run: `cd agent-eval-dashboard && uv run pytest tests/test_report.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'agent_eval_dashboard.report'`.

- [ ] **Step 3: Write `report.py`**

```python
"""Part 2: read the runs from the SQLite file, check them and group them by setup."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path


class NoRunsFound(Exception):
    """The file or the experiment has no runs."""


def load_runs(db_path: str | Path, experiment: str | None = None) -> list[dict]:
    """Read every run (with its cases) from the file, oldest first.

    Raises:
        NoRunsFound: the file is missing, has no tables, or has no matching runs.
    """
    path = Path(db_path)
    where = f"for {experiment}" if experiment else f"in {path.name}"
    if not path.is_file():
        raise NoRunsFound(f"no runs found {where} (file not found: {path})")
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        sql = "SELECT * FROM runs" + (" WHERE experiment = ?" if experiment else "") + " ORDER BY rowid"
        runs = [dict(r) for r in conn.execute(sql, (experiment,) if experiment else ())]
        for run in runs:
            run["tools"] = json.loads(run["tools"])
            run["cases"] = [
                {**dict(c), "expected_tools": json.loads(c["expected_tools"]),
                 "called": json.loads(c["called"])}
                for c in conn.execute("SELECT * FROM cases WHERE run_id = ? ORDER BY rowid",
                                      (run["run_id"],))
            ]
    except sqlite3.OperationalError as e:  # for example: no such table
        raise NoRunsFound(f"no runs found {where} ({e})") from e
    finally:
        conn.close()
    if not runs:
        raise NoRunsFound(f"no runs found {where}")
    return runs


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


def build_report(runs: list[dict], title: str) -> dict:
    """Group runs by setup (model + label) and work out everything the page shows."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for run in runs:
        groups.setdefault((run["model"], run["label"]), []).append(run)

    setups = [_setup(model, label, setup_runs) for (model, label), setup_runs in groups.items()]

    # Every case id, in first-seen order, with every input it was given.
    seen: dict[str, dict] = {}
    for run in runs:
        for c in run["cases"]:
            entry = seen.setdefault(c["case_id"], {"inputs": set()})
            entry["inputs"].add(c["input"])
            entry["latest"] = c

    cases = []
    for case_id, entry in seen.items():
        cells = []
        for setup_runs in groups.values():
            results = [
                {"run_no": n, "verdict": c["verdict"], "reason": c["reason"], "called": c["called"],
                 "answer": c["answer"], "cost_usd": c["cost_usd"]}
                for n, run in enumerate(setup_runs, start=1)
                for c in run["cases"] if c["case_id"] == case_id
            ]
            verdicts = [r["verdict"] for r in results]
            cells.append({"word": cell_word(verdicts), "passed": verdicts.count("PASS"),
                          "judged": len([v for v in verdicts if v != "ERROR"]),
                          "errors": verdicts.count("ERROR"), "results": results})
        cases.append({"case_id": case_id, "input": entry["latest"]["input"],
                      "expected_tools": entry["latest"]["expected_tools"],
                      "input_changed": len(entry["inputs"]) > 1, "cells": cells})

    first = setups[0]
    same = all((s["tools"], s["system_prompt"]) == (first["tools"], first["system_prompt"]) for s in setups)
    return {"title": title, "same_inputs": same, "setups": setups, "cases": cases}


def _setup(model: str, label: str, setup_runs: list[dict]) -> dict:
    """One column: its name, pass rate and cost."""
    all_cases = [c for run in setup_runs for c in run["cases"]]
    judged = [c for c in all_cases if c["verdict"] != "ERROR"]
    costs = [c["cost_usd"] for c in all_cases if c["cost_usd"] is not None]
    total = sum(costs) if costs else None
    latest = setup_runs[-1]
    return {
        "name": f"{model} · {label}", "model": model, "label": label,
        "harness": " / ".join(sorted({run["harness"] for run in setup_runs})),
        "runs": len(setup_runs),
        "passed": sum(c["verdict"] == "PASS" for c in judged), "judged": len(judged),
        "cost_total": total, "cost_per_run": None if total is None else total / len(setup_runs),
        "system_prompt": latest["system_prompt"], "tools": latest["tools"],
    }
```

- [ ] **Step 4: Run and see them pass**

Run: `cd agent-eval-dashboard && uv run pytest -v`
Expected: every test PASS (T0–T6, T8–T13, T15, T16).

- [ ] **Step 5: Checkpoint** (commit only if the user says so): `Add report reader and grouping`

---

### Task 4: The HTML page and the command

**Why:** this is Step 3 of the design: one command, one self-contained file.

**Files:**
- Create: `agent-eval-dashboard/src/agent_eval_dashboard/template.html`
- Modify: `agent-eval-dashboard/src/agent_eval_dashboard/report.py` (add `render_html`)
- Modify: `agent-eval-dashboard/src/agent_eval_dashboard/cli.py` (real `main`)
- Modify: `agent-eval-dashboard/tests/test_cli.py` (add tests)

**Interfaces:**
- Consumes: `load_runs`, `build_report`, `NoRunsFound` from Task 3.
- Produces: `render_html(report) -> str`. `cli.main(argv) -> int`: 0 on success, 1 with `agent-eval-dashboard: no runs found ...` on stderr.

**Rules to remember:**
- The template has exactly one placeholder: `/*__REPORT_DATA__*/null`.
- The JSON is put in with `.replace("</", "<\\/")`. Why: an answer that says `</script>` would end the script tag early.
- The template is loaded with `importlib.resources`, so it works after `pip install`.
- Reference look: tab F ("final") of the mock-up at a local file, `eval-ui-options.html` (the file may be gone after a reboot; the template below is complete without it).
- Taken **out** of tab F: the Latest/All toggle, the "previous batch" arrows, tokens/turns/time (`metLine`, `hot`), the check grids (`ARGS`, `TESTS`, `checksFor`), the other tabs, the Figtree web font (system fonts instead, so it works offline).

- [ ] **Step 1: Write the failing tests (T6, T7, T9, T14)**

Add to `tests/test_cli.py` (the 2 imports go at the top, under the existing ones):

```python
from agent_eval_dashboard import cli
from agent_eval_dashboard.report import build_report, load_runs, render_html


def test_t7_end_to_end_page_has_case_ids_and_setup_names(db: Path, add_run, tmp_path: Path) -> None:
    add_run({"c01": "PASS", "c02": "FAIL"}, model="haiku", label="clear")
    add_run({"c01": "FAIL", "c02": "ERROR"}, model="haiku", label="vague")
    out = tmp_path / "report.html"
    assert cli.main([str(db), "--experiment", "exp-a", "-o", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    for text in ("c01", "c02", "haiku · clear", "haiku · vague"):
        assert text in page
    assert "/*__REPORT_DATA__*/" not in page            # data was put in
    assert "<script src" not in page and "<link" not in page   # self-contained


def test_t6_cli_shows_only_that_experiment(db: Path, add_run, tmp_path: Path) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a", model="haiku")
    add_run({"c01": "PASS"}, experiment="exp-b", model="opus")
    out = tmp_path / "report.html"
    assert cli.main([str(db), "--experiment", "exp-a", "-o", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "haiku" in page and "opus" not in page


def test_t9_cli_no_runs_exits_1_with_message(db: Path, add_run, tmp_path: Path, capsys) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a")
    out = tmp_path / "report.html"
    assert cli.main([str(db), "--experiment", "exp-z", "-o", str(out)]) == 1
    assert "no runs found for exp-z" in capsys.readouterr().err
    assert not out.exists()


def test_t14_script_tag_in_answer_does_not_break_page(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, answer="</script><b>boom</b>")
    page = render_html(build_report(load_runs(db), title="t"))
    assert page.count("</script>") == 1
    assert "boom" in page   # the answer is still in the data, not dropped
```

- [ ] **Step 2: Run and see them fail**

Run: `cd agent-eval-dashboard && uv run pytest tests/test_cli.py -v`
Expected: FAIL with `ImportError: cannot import name 'render_html'`.

- [ ] **Step 3: Write `template.html`**

What the page does:
1. Score cards: `passed / judged`, cost per run (or "not recorded"), total cost in small text.
2. Grid: rows = cases, columns = setups, header = setup name + harness.
3. Cell: the word, plus `passed/judged` when there is more than 1 judged run. ERROR is grey. A cell with judged runs and ERROR runs adds a small grey line, for example `+1 error`.
4. Warning line on a row whose input changed.
5. Click a row (or press Enter): the panel opens right under it. Click again: it closes. Opening one closes the other.
6. Panel: 1. Input · 2. Tools given (once, or per setup) · 3. Expected · 4. Table of every setup × run (tools called with args, verdict + reason, cost, closed "show answer").

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent eval report</title>
<style>
:root{color-scheme:light dark;
 --bg:light-dark(#fff,#0e1116);--ink:light-dark(#111418,#e9edf2);--mute:light-dark(#5b636d,#9aa4af);
 --line:light-dark(#e3e6ea,#262c34);--panel:light-dark(#f6f7f9,#161b22);
 --pass:light-dark(#00874c,#2fc47f);--passbg:light-dark(#e3f5ec,#10291d);
 --fail:light-dark(#d4211b,#ff5a52);--failbg:light-dark(#fde6e5,#341614);
 --flaky:light-dark(#9a5b00,#ffb84d);--flakybg:light-dark(#fff1d6,#33270f);
 --errbg:light-dark(#eceef1,#20262e);--blue:light-dark(#0a5cff,#5b93ff)}
*{box-sizing:border-box;min-width:0}
body{background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0}
main{max-width:1340px;margin:0 auto;padding:32px max(4vw,16px)}
h1{font-size:clamp(28px,4vw,40px);line-height:1.1;margin:0 0 20px;font-weight:800}
.scores{display:grid;grid-template-columns:repeat(auto-fit,minmax(13em,1fr));gap:12px;margin-bottom:18px}
.score{border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.score .n{font-size:30px;font-weight:800;line-height:1}
.l,.small,.id,.harness{color:var(--mute);font-size:13px}
.legend{display:flex;flex-wrap:wrap;gap:16px;font-size:13px;color:var(--mute);margin:0 0 12px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}
th{text-align:left;font-weight:600;color:var(--mute);padding:8px 10px;border-bottom:1px solid var(--line)}
td{padding:10px;border-bottom:1px solid var(--line);vertical-align:top}
tr.fq{cursor:pointer}
tr.fq:hover,tr.fq.on{background:color-mix(in srgb,var(--blue) 8%,transparent)}
tr.openrow>td{padding:0 0 10px}
tr.mstart>td{border-top:2px solid var(--line)}
.q{font-weight:600;min-width:200px}
.warn{color:var(--flaky);font-size:13px;font-weight:600;margin-top:4px}
.cell{border-radius:8px;padding:8px 10px;min-width:130px}
.cell.p{background:var(--passbg)}.cell.f{background:var(--failbg)}
.cell.k{background:var(--flakybg)}.cell.e{background:var(--errbg)}
.tag{font-weight:800;font-size:12px;letter-spacing:.02em}
.p .tag,.tag.p{color:var(--pass)}.f .tag,.tag.f{color:var(--fail)}
.k .tag,.tag.k{color:var(--flaky)}.e .tag,.tag.e{color:var(--mute)}
.rate{font-size:20px;font-weight:800}
.story{border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:4px 0;background:var(--bg)}
.step{display:grid;grid-template-columns:120px minmax(0,1fr);gap:12px;padding:12px 0;border-top:1px solid var(--line)}
.step:first-child{border-top:0}
.step .k{font-size:13px;font-weight:600;color:var(--mute)}
.bubble{white-space:pre-wrap}
code{font:13px ui-monospace,Menlo,monospace;background:var(--panel);padding:2px 6px;border-radius:5px;overflow-wrap:anywhere}
h4{margin:8px 0 4px;font-size:14px}
ul{margin:4px 0;padding-left:18px}
details summary{cursor:pointer;color:var(--blue);font-size:13px}
@media(max-width:700px){.step{grid-template-columns:minmax(0,1fr);gap:4px}th,td{padding:6px 4px}}
</style>
</head>
<body>
<main id="app"></main>
<script>
const R = /*__REPORT_DATA__*/null;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const money = n => n == null ? "not recorded" : "$" + n.toFixed(4);
const want = t => t.length ? t.join(", ") : "no tool";
const call = c => `<code>${esc(c.tool)}(${esc(Object.entries(c.args || {}).map(([k, v]) => k + "=" + JSON.stringify(v)).join(", "))})</code>`;
const CLS = {PASS: "p", STABLE: "p", FAIL: "f", "ALWAYS FAILS": "f", FLAKY: "k", ERROR: "e", "": "e"};
let openCase = null;

function cards() {
  return R.setups.map(s => `<div class="score">
    <div class="n">${s.passed} / ${s.judged}</div>
    <div class="l">${esc(s.name)} · ${s.runs} ${s.runs === 1 ? "run" : "runs"}</div>
    <div>Cost per run: <b>${money(s.cost_per_run)}</b></div>
    ${s.cost_total == null ? "" : `<div class="small">total ${money(s.cost_total)}</div>`}
  </div>`).join("");
}

function toolsBlock(s) {
  const prompt = s.system_prompt ? `<div class="small">System prompt</div><div class="bubble">${esc(s.system_prompt)}</div>` : "";
  const tools = s.tools.map(t => `<li><code>${esc(t.name)}</code>${t.shown_name !== t.name ? ` shown as <code>${esc(t.shown_name)}</code>` : ""}: ${esc(t.description)}</li>`).join("");
  return `${prompt}<ul>${tools}</ul>`;
}

function panel(c) {
  const given = R.same_inputs ? toolsBlock(R.setups[0])
    : R.setups.map(s => `<h4>${esc(s.name)}</h4>${toolsBlock(s)}`).join("");
  const expected = c.expected_tools.length ? c.expected_tools.map(t => `<code>${esc(t)}</code>`).join(" + ") : "<b>No tool</b>";
  const rows = R.setups.map((s, i) => c.cells[i].results.map((r, j) => `<tr${j === 0 ? ' class="mstart"' : ""}>
    <td>${j === 0 ? `<b>${esc(s.name)}</b>` : ""}</td>
    <td>Run ${r.run_no}</td>
    <td>${r.called.length ? r.called.map(call).join("<br>") : "<b>No tool</b>"}</td>
    <td><span class="tag ${CLS[r.verdict]}">${r.verdict}</span> ${esc(r.reason)}</td>
    <td>${r.cost_usd == null ? "—" : money(r.cost_usd)}</td>
    <td>${r.answer ? `<details><summary>show answer</summary><div class="bubble">${esc(r.answer)}</div></details>` : ""}</td>
  </tr>`).join("")).join("");
  return `<div class="story">
    <div class="step"><div class="k">1. Input</div><div class="bubble">${esc(c.input)}</div></div>
    <div class="step"><div class="k">2. Tools given</div><div>${given}</div></div>
    <div class="step"><div class="k">3. Expected</div><div>${expected}</div></div>
    <div class="step"><div class="k">4. Every run</div><div class="scroll"><table>
      <thead><tr><th>Setup</th><th>Run</th><th>Tools called</th><th>Result</th><th>Cost</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div></div>
  </div>`;
}

function draw() {
  const rows = R.cases.map(c => {
    const warn = c.input_changed ? `<div class="warn">Warning: this case had a different input in another run</div>` : "";
    const cells = c.cells.map(cell => `<td><div class="cell ${CLS[cell.word]}"><span class="tag">${cell.word || "—"}</span>${cell.judged > 1 ? `<div class="rate">${cell.passed}/${cell.judged}</div>` : ""}${cell.errors && cell.judged ? `<div class="small">+${cell.errors} ${cell.errors === 1 ? "error" : "errors"}</div>` : ""}</div></td>`).join("");
    const open = openCase === c.case_id;
    const row = `<tr class="fq${open ? " on" : ""}" data-case="${esc(c.case_id)}" tabindex="0" role="button">
      <td class="q"><div class="id">${esc(c.case_id)} · expects ${esc(want(c.expected_tools))}</div>${esc(c.input)}${warn}</td>${cells}</tr>`;
    return open ? row + `<tr class="openrow"><td colspan="${R.setups.length + 1}">${panel(c)}</td></tr>` : row;
  }).join("");
  document.getElementById("app").innerHTML = `
    <h1>${esc(R.title)}</h1>
    <div class="scores">${cards()}</div>
    <div class="legend">
      <span><span class="tag p">STABLE</span> all runs pass</span>
      <span><span class="tag k">FLAKY</span> some runs pass</span>
      <span><span class="tag f">ALWAYS FAILS</span> no run passes</span>
      <span><span class="tag e">ERROR</span> crashed, not counted</span>
      <span>Click a row to see the details.</span>
    </div>
    <div class="scroll"><table>
      <thead><tr><th>Case</th>${R.setups.map(s => `<th>${esc(s.name)}<div class="harness">${esc(s.harness)}</div></th>`).join("")}</tr></thead>
      <tbody>${rows}</tbody></table></div>`;
}

function toggle(e) {
  if (e.target.closest(".openrow")) return;      // clicks inside the panel do nothing
  const row = e.target.closest("tr.fq");
  if (!row) return;
  openCase = openCase === row.dataset.case ? null : row.dataset.case;
  draw();
}
document.addEventListener("click", toggle);
document.addEventListener("keydown", e => { if (e.key === "Enter") toggle(e); });
draw();
</script>
</body>
</html>
```

- [ ] **Step 4: Add `render_html` to `report.py`**

Add at the top: `from importlib import resources`. Add at the bottom:

```python
PLACEHOLDER = "/*__REPORT_DATA__*/null"


def render_html(report: dict) -> str:
    """Put the report data inside the page template. The result is one self-contained file."""
    template = resources.files("agent_eval_dashboard").joinpath("template.html").read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise RuntimeError("template.html has no data placeholder")
    data = json.dumps(report, ensure_ascii=False).replace("</", "<\\/")
    return template.replace(PLACEHOLDER, data)
```

- [ ] **Step 5: Fill in `cli.main`**

Replace `main` in `cli.py` (keep `parse_args`). Add `import sys` and `from agent_eval_dashboard import report`.

```python
def main(argv: list[str] | None = None) -> int:
    """The command starts here.

    Returns:
        0 when the page was written, 1 when there are no runs to show.
    """
    args = parse_args(argv)
    try:
        runs = report.load_runs(args.db, args.experiment)
    except report.NoRunsFound as e:
        print(f"agent-eval-dashboard: {e}", file=sys.stderr)
        return 1
    page = report.render_html(report.build_report(runs, title=args.experiment or "All experiments"))
    args.output.write_text(page, encoding="utf-8")
    print(f"Wrote {args.output} ({len(runs)} runs)")
    return 0
```

- [ ] **Step 6: Run all tests**

Run: `cd agent-eval-dashboard && uv run pytest -v`
Expected: every test PASS (T0–T16).

- [ ] **Step 7: Check the template ships in the package**

Why: tests run from the source folder, so they never notice a missing `template.html` in the wheel.

Run: `cd agent-eval-dashboard && uv build && unzip -l dist/*.whl | grep template.html`
Expected: one line with `agent_eval_dashboard/template.html`.
Then: `rm -rf dist`

- [ ] **Step 8: Checkpoint** (commit only if the user says so): `Add HTML page and agent-eval-dashboard command`

---

### Task 5: README with the 4 steps

**Why:** a stranger must be able to use the library from the README alone.

**Files:**
- Modify: `agent-eval-dashboard/README.md`

- [ ] **Step 1: Write the README**

Content, in this order (copy the code from design section 4, with the real names from this plan):

1. One-line idea + "a learning tool, not a production product".
2. **Step 1: Install**
   - From this repo: `uv add --editable ../agent-eval-dashboard` (or `pip install -e ../agent-eval-dashboard`).
3. **Step 2: Add the recorder** — this snippet. It runs as it is (a 1-case list and a stand-in agent), so a reader can try it before wiring in a real agent:

   ```python
   from agent_eval_dashboard import EvalLog

   SYSTEM_PROMPT = "You are a shop support assistant."
   cases = [{"id": "c01", "question": "Where is my order 1003?", "expected_tools": ["get_order"]}]


   def run_my_agent(question):  # stand-in: replace with your real agent
       calls = [{"tool": "get_order", "args": {"order_id": "1003"}}]
       return calls, "Your order 1003 has shipped.", None  # calls, answer, cost


   # NEW 1: start a record for this run
   log = EvalLog(
       db="evals.db",
       experiment="exp03-tool-choice",
       model="claude-haiku-5-5",
       harness="claude-agent-sdk",
       label="clear tools",
       system_prompt=SYSTEM_PROMPT,  # optional
       tools=[{"name": "get_order", "description": "Look up one order by its ID."}],
   )

   for case in cases:
       try:
           calls, answer, cost = run_my_agent(case["question"])               # your code
           passed = {c["tool"] for c in calls} == set(case["expected_tools"])  # your check
           # NEW 2: save the result of one case
           log.case(case["id"], case["question"], case["expected_tools"], calls,
                    passed=passed, reason="same as expected" if passed else "different tools",
                    answer=answer, cost_usd=cost)
       except Exception as e:
           # NEW 2b: the case crashed, so save it as an error
           log.error(case["id"], case["question"], case["expected_tools"],
                     reason=f"{type(e).__name__}: {e}")

   # NEW 3: finish the run
   log.close()
   ```

   - Why `f"{type(e).__name__}: {e}"`: `str(TimeoutError())` is empty, and the recorder rejects an empty reason. Exp 03 uses the same format.
   - Notes under the snippet: `passed` must be `True`/`False`; `tools` items need `name` and `description`; `shown_name` is optional.
4. **Step 3: Build the page** — `agent-eval-dashboard evals.db --experiment exp03-tool-choice -o report.html`.
5. **Step 4: Open the page** — double-click `report.html`. No server, no internet.
6. **What the cell words mean** — PASS, FAIL, STABLE, FLAKY, ALWAYS FAILS, ERROR (grey, not counted).
7. **Run the tests** — `uv run pytest`.

- [ ] **Step 2: Check the code in the README really runs**

Copy the Step 2 snippet, unchanged, into `/tmp/readme_check/snippet.py`. Then:

```bash
cd /tmp/readme_check
uv run --project agent-eval-dashboard python snippet.py
uv run --project agent-eval-dashboard agent-eval-dashboard evals.db --experiment exp03-tool-choice -o report.html
```

Expected: no error, `Wrote report.html (1 runs)`. Then `rm -rf /tmp/readme_check`.

- [ ] **Step 3: Checkpoint** (commit only if the user says so): `Add README with the 4 steps`

---

### Task 6: Exp 03 uses the library

**Why:** Exp 03 is the first real user. If it is awkward here, it is awkward for everyone (design §9).

**Files:**
- Modify: `experiment-03-tool-choice/pyproject.toml` (via `uv add`)
- Modify: `experiment-03-tool-choice/experiment.py`
- Modify: `experiment-03-tool-choice/tests/test_agent.py`
- Modify: `experiment-03-tool-choice/README.md`
- Modify: `experiment-03-tool-choice/.gitignore`
- Do NOT touch: `agent.py`, `fixtures/`, `logs/` (the 3 old JSONL logs stay).

**Interfaces:**
- Consumes: `EvalLog` (Task 2).
- Produces: `experiment.main(argv) -> int` with options `--tools clear|vague`, `--model M [M ...]`, `--repeat N`, `--db PATH`. `experiment.tools_for_log(labels) -> list[dict]`.

**Traps (read before coding):**
- **A new `Run` for every (model, repeat).** Case ids repeat, so a reused `Run` would leak repeat 1's receipts into repeat 2.
- **`--log-dir` is replaced by `--db`.** Default: `experiment-03-tool-choice/evals.db`.
- **Fake runs never go into the real `evals.db`.** A setup is model + label, so a fake "haiku · clear tools" run would mix into the real column. Tests and manual checks always pass `--db`.
- `harness` is `"fake-agent"` when `EXP03_FAKE_AGENT` is set, else `"claude-agent-sdk"`.
- `label` is `"clear tools"` or `"vague tools"`.
- `called` is `[{"tool": r["tool"], "args": r["args"]} for r in receipts]`. `judge()` still gets only the names.
- `EXP03_FAKE_AGENT=boom` already makes `run_fake_agent` raise `ValueError`. E4 uses this. No new fake mode needed.
- Live progress still prints to the terminal (`Run.log` now only prints).

- [ ] **Step 1: Install the library from the folder**

Run: `cd experiment-03-tool-choice && uv add --editable ../agent-eval-dashboard`

Expected in `pyproject.toml` (order may differ):

```toml
dependencies = ["agent-eval-dashboard", "claude-agent-sdk"]

[tool.uv.sources]
agent-eval-dashboard = { path = "../agent-eval-dashboard", editable = true }
```

Why editable: library changes show up in Exp 03 without reinstalling.

- [ ] **Step 2: Rewrite the 3 run tests and add 2 new ones (E1–E5)**

In `tests/test_agent.py`:
- Delete `read_log` and the old `fake_run`.
- Keep `import json` (still used by `tool_text` and E3). Add `import sqlite3`.
- Replace `test_honest_fake_scores_all_cases`, `test_wrong_fake_passes_only_get_order_cases`, `test_receipts_are_logged_per_case` with the tests below.
- Keep every judge test and tool test as they are.

```python
def read_db(db: Path) -> tuple[list[dict], list[dict]]:
    """All runs and all cases in the db, in the order they were saved."""
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    runs = [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY rowid")]
    cases = [dict(r) for r in conn.execute("SELECT * FROM cases ORDER BY rowid")]
    conn.close()
    return runs, cases


def fake_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, *extra: str) -> tuple[list[dict], list[dict]]:
    """Run all cases with the fake agent into a temp db and return its rows."""
    monkeypatch.setenv("EXP03_FAKE_AGENT", mode)
    db = tmp_path / "evals.db"
    assert experiment.main(["--db", str(db), *extra]) == 0
    return read_db(db)


# ---- A whole run with the fake agent ----


def test_e1_honest_fake_saves_one_run_all_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs, cases = fake_run(tmp_path, monkeypatch, "honest")
    (run,) = runs
    assert (run["experiment"], run["label"], run["harness"]) == ("exp03-tool-choice", "clear tools", "fake-agent")
    assert run["model"] == agent.DEFAULT_MODEL
    assert run["system_prompt"] == agent.SYSTEM_PROMPT
    assert len(cases) == len(agent.load_json("cases.json"))
    assert {c["verdict"] for c in cases} == {"PASS"}


def test_e2_wrong_fake_passes_only_get_order_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, cases = fake_run(tmp_path, monkeypatch, "wrong")
    fixture = agent.load_json("cases.json")
    expected_passes = sum(1 for c in fixture if c["expected_tools"] == ["get_order"])
    assert sum(c["verdict"] == "PASS" for c in cases) == expected_passes
    assert len(cases) == len(fixture)


def test_e3_vague_run_saves_both_names_and_real_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs, cases = fake_run(tmp_path, monkeypatch, "honest", "--tools", "vague")
    tools = {t["name"]: t for t in json.loads(runs[0]["tools"])}
    assert runs[0]["label"] == "vague tools"
    assert tools["get_order"]["shown_name"] == experiment.VAGUE_LABELS["get_order"]["name"]
    assert tools["get_order"]["description"] == experiment.VAGUE_LABELS["get_order"]["description"]
    calls = [call for c in cases for call in json.loads(c["called"])]
    fixture = agent.load_json("cases.json")
    assert len(calls) == sum(len(c["expected_tools"]) for c in fixture)
    assert {call["tool"] for call in calls} <= {"get_order", "search_help"}   # real names
    assert all("args" in call for call in calls)


def test_e4_crashing_case_is_error_and_run_goes_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # "boom" is not a fake mode, so run_fake_agent raises ValueError on every case.
    runs, cases = fake_run(tmp_path, monkeypatch, "boom")
    assert len(runs) == 1
    assert len(cases) == len(agent.load_json("cases.json"))   # it went on after each crash
    assert {c["verdict"] for c in cases} == {"ERROR"}
    assert "unknown EXP03_FAKE_AGENT value" in cases[0]["reason"]


def test_e5_several_models_and_repeats_make_one_run_each(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs, cases = fake_run(tmp_path, monkeypatch, "honest", "--model", "m-one", "m-two", "--repeat", "2")
    assert [r["model"] for r in runs] == ["m-one", "m-one", "m-two", "m-two"]
    assert len({r["run_id"] for r in runs}) == 4
    per_run = len(agent.load_json("cases.json"))
    assert len(cases) == 4 * per_run
    for run in runs:   # receipts did not leak between runs
        assert sum(c["run_id"] == run["run_id"] for c in cases) == per_run
```

- [ ] **Step 3: Run and see the new tests fail**

Run: `cd experiment-03-tool-choice && uv run pytest -v`
Expected: judge and tool tests PASS. `test_e1`–`test_e5` FAIL (`unrecognized arguments: --db`).

- [ ] **Step 4: Change `experiment.py`**

4a. Imports and settings. Remove `import json`, `import time` stays (for printing), remove `import uuid`. Add:

```python
from agent_eval_dashboard import EvalLog
```

Replace `DEFAULT_LOG_DIR = agent.HERE / "logs"` with:

```python
DEFAULT_DB = agent.HERE / "evals.db"
EXPERIMENT = "exp03-tool-choice"
```

4b. `main` and `parse_args`:

```python
def main(argv: list[str]) -> int:
    """The program starts here. One run per (model, repeat), all saved to the same db.

    Returns:
        The exit code: 0 = all runs finished (whatever the score).
    """
    args = parse_args(argv=argv)
    # The free tests set EXP03_FAKE_AGENT, so no Claude call is paid for.
    fake_agent = os.environ.get("EXP03_FAKE_AGENT")
    for model in args.model:
        for _ in range(args.repeat):
            # A fresh Run each time: case ids repeat, so receipts must not be shared.
            run = Run.create(args=args, model=model, fake_agent=fake_agent)
            try:
                asyncio.run(run_all_cases(run=run, fake_agent=fake_agent))
            finally:
                run.eval_log.close()
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Turn the command-line words into named options.

    Returns:
        The options: tools ("clear" or "vague"), model (a list), repeat and db.
    """
    parser = argparse.ArgumentParser(description="Experiment 03: tool-choice test on 10 cases.")
    parser.add_argument("--tools", choices=["clear", "vague"], default="clear")
    parser.add_argument("--model", nargs="+", default=[agent.DEFAULT_MODEL])
    parser.add_argument("--repeat", type=int, default=1, help="runs per model")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args(args=argv)
    if args.repeat < 1:
        parser.error("--repeat must be 1 or more")
    return args
```

4c. The loop in `run_all_cases`. Steps 1–5 stay the same, plus `errors = 0` next to `passes`. Replace steps 9–14 with:

```python
        # STEP 9: Run the agent and judge it. A crash in one case must not stop the run.
        try:
            if fake_agent:
                outcome = await run_fake_agent(tools=tools, case=case, mode=fake_agent)
            else:
                outcome = await agent.run_agent(tools=tools, question=case["question"], model=run.model)
            # STEP 10: Keep only this case's receipts.
            receipts = [r for r in run.receipts if r["case_id"] == case["case_id"]]
            # STEP 11: Compare the expected tools with the tools that really ran.
            verdict = judge(expected=case["expected_tools"], called=[r["tool"] for r in receipts])
        except Exception as e:  # noqa: BLE001 - any crash becomes an ERROR row
            reason = f"{type(e).__name__}: {e}"
            run.eval_log.error(case["case_id"], case["question"], case["expected_tools"], reason=reason)
            run.log("CASE_ERROR", case_id=case["case_id"], reason=reason)
            errors += 1
            continue

        # STEP 12: Count the pass and the cost. Fake agents have no cost (None).
        passes += verdict["passed"]
        total_cost += outcome.cost_usd or 0.0

        # STEP 13: Save the case in evals.db (real tool names, with their args).
        run.eval_log.case(
            case["case_id"], case["question"], case["expected_tools"],
            [{"tool": r["tool"], "args": r["args"]} for r in receipts],
            passed=verdict["passed"], reason=verdict["reason"],
            answer=outcome.answer, cost_usd=outcome.cost_usd,
        )
        run.log("CASE_JUDGED", case_id=case["case_id"], verdict="PASS" if verdict["passed"] else "FAIL",
                reason=verdict["reason"])
```

Step 15 (after the loop):

```python
    run.log("SCORE", passes=passes, judged=len(cases) - errors, errors=errors,
            tools=run.tools_style, model=run.model, cost_usd=round(total_cost, 4))
```

4d. The tools list for the db (put it in section 4, HELPERS):

```python
def tools_for_log(labels: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    """The tools as the model saw them, for the db: real name, shown name, description.

    Args:
        labels: agent.TOOL_LABELS or VAGUE_LABELS (keys are the real names).
    """
    return [
        {"name": real, "shown_name": label["name"], "description": label["description"]}
        for real, label in labels.items()
    ]
```

4e. `Run`: drop `run_id` and `log_path`, add `eval_log`. `create` takes the model and the fake mode. `log` only prints.

```python
@dataclass
class Run:
    """Everything one run needs. Passed to each step, never hidden in a global.

    eval_log: the recorder for this run (writes evals.db).
    tools_style: "clear" or "vague" (which labels the model sees).
    model: the Claude model ID.
    case_id: the case that is running now. Receipts are tagged with it.
    receipts: one entry per real tool call, in order.
    """

    eval_log: EvalLog
    tools_style: str
    model: str
    case_id: str = ""
    receipts: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def create(cls, args: argparse.Namespace, model: str, fake_agent: str | None) -> Run:
        """Start a new run: one new row in the db's runs table."""
        labels = VAGUE_LABELS if args.tools == "vague" else agent.TOOL_LABELS
        eval_log = EvalLog(
            db=args.db,
            experiment=EXPERIMENT,
            model=model,
            harness="fake-agent" if fake_agent else "claude-agent-sdk",
            label=f"{args.tools} tools",
            system_prompt=agent.SYSTEM_PROMPT,
            tools=tools_for_log(labels),
        )
        return cls(eval_log=eval_log, tools_style=args.tools, model=model)

    def receipt(self, tool_name: str, args: dict[str, Any]) -> None:
        """Record that a tool really ran. The agent's tools call this (on_call)."""
        self.receipts.append({"case_id": self.case_id, "tool": tool_name, "args": args})
        self.log("TOOL_CALLED", case_id=self.case_id, tool=tool_name, args=args)

    def log(self, event: str, **fields: Any) -> None:
        """Print one short progress line to the terminal (the db is written by eval_log)."""
        details = "  ".join(f"{k}={v}" for k, v in fields.items())
        print(f"{time.strftime('%H:%M:%S')}  {self.eval_log.run_id}  {event}  {details}", flush=True)
```

4f. Update the module docstring: section 4 is "the run's settings, the receipts and the progress print"; the run commands list `--model haiku sonnet --repeat 3` and say results go to `evals.db`.

- [ ] **Step 5: Run all Exp 03 tests**

Run: `cd experiment-03-tool-choice && uv run pytest -v`
Expected: every test PASS (judge tests, tool tests, E1–E5). The `real` tests are skipped by `addopts`.

- [ ] **Step 6: Update README and .gitignore**

`.gitignore`: add two lines `evals.db` and `report.html`.

`README.md`: replace the commands block with:

```bash
uv sync
uv run pytest                                              # free tests, no Claude call
uv run python experiment.py                                # real run, clear tools (costs money)
uv run python experiment.py --tools vague                  # real run, vague tools
uv run python experiment.py --model claude-haiku-5-5 claude-sonnet-5-5 --repeat 3   # full comparison
uv run agent-eval-dashboard evals.db --experiment exp03-tool-choice -o report.html  # the page
```

And replace "Each run writes `logs/<run_id>.jsonl`" with: "Each run is saved in `evals.db`. The old JSONL logs in `logs/` are kept but no longer written."

- [ ] **Step 7: Run both test suites once more**

Run:

```bash
cd agent-eval-dashboard && uv run pytest
cd experiment-03-tool-choice && uv run pytest
```

Expected: both green.

- [ ] **Step 8: Checkpoint** (commit only if the user says so): `Exp 03: record runs with agent-eval-dashboard`

---

### Task 7: Final manual check (free, fake agent)

**Why:** one real look at the page made from real Exp 03 code, with the library installed as a package in Exp 03's venv.

No new tests. No code changes. Use a scratch db so the real `evals.db` stays clean.

- [ ] **Step 1: Make 4 fake runs into a scratch db**

```bash
cd experiment-03-tool-choice
DB=/tmp/exp03-check.db
EXP03_FAKE_AGENT=honest uv run python experiment.py --db $DB --repeat 2
EXP03_FAKE_AGENT=wrong  uv run python experiment.py --db $DB
EXP03_FAKE_AGENT=honest uv run python experiment.py --db $DB --tools vague
```

Expected: progress lines print for each case; no traceback.

- [ ] **Step 2: Build the page with Exp 03's copy of the command**

```bash
uv run agent-eval-dashboard /tmp/exp03-check.db --experiment exp03-tool-choice -o /tmp/exp03-check.html
open /tmp/exp03-check.html
```

- [ ] **Step 3: Check these by eye**

- [ ] 2 columns: `claude-haiku-5-5 · clear tools` and `claude-haiku-5-5 · vague tools`. Header says `fake-agent`.
- [ ] Clear column: c01–c04 STABLE `3/3`; c05–c10 FLAKY `2/3`.
- [ ] Vague column: every cell PASS.
- [ ] Score cards: clear `24 / 30`, vague `10 / 10`, cost "not recorded".
- [ ] Click c05: the panel opens right under it. Tools given shows both setups (vague shows `get_order shown as lookup`).
- [ ] The panel's table lists clear runs 1–3 and vague run 1; run 3 called `get_order(order_id="1001")` and says FAIL.
- [ ] "show answer" is closed; opening it shows `fake answer`.
- [ ] Click c05 again: it closes. Click c01, then c02: only c02 is open.
- [ ] Error check: `uv run agent-eval-dashboard /tmp/exp03-check.db --experiment nope` prints `no runs found for nope` and exits 1 (`echo $?`).

- [ ] **Step 4: Clean up**

`rm /tmp/exp03-check.db /tmp/exp03-check.html`

- [ ] **Step 5: Tell the user it is done.** The real comparison (`--model ... --repeat 3`, costs money) is the user's call.

---

## Choices made where the design was open

- `passed: bool`, no verdict argument (approved). See Task 2.
- Save each case at once (approved). See Task 2.
- 1 PASS + 1 ERROR shows PASS; the cell adds "+1 error" (approved). See Task 3.
- `--db` replaces `--log-dir` in Exp 03 (approved). See Task 6.
- 2nd argument is `input_text`. See Task 2.
- Cost per run and "not recorded". See Task 3 rules.
- Changed input shows the latest input + a warning. See Task 3 rules.
- Missing db file = "no runs found", file not created. See Task 3 rules.
- Crash reason format `f"{type(e).__name__}: {e}"`. See Tasks 5 and 6.
- Fake runs use harness `fake-agent`. See Task 6.
