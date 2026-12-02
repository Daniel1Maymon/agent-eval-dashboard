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
