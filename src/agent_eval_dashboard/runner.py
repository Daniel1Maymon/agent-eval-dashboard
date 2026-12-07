"""Part 2: the runner. Runs the agent on every case, checks it and saves it through EvalLog."""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_eval_dashboard.recorder import EvalLog, new_id

CASE_KEYS = ("case_id", "input", "expected_tools")
RESULT_LIMIT = 10_000   # bytes of a tool result kept in evals.db; a longer result is cut
ASYNC_IN_LOOP = ("run_eval can't run an async agent inside a running event loop (Jupyter); "
                 "call it from a normal script, or use a sync agent")


class _AsyncInLoop(RuntimeError):
    """An async agent inside a running event loop. Not an agent crash: the run stops."""


@dataclass
class AgentResult:
    """What my_agent returns. It does not check itself; run_eval checks it."""

    calls: list[dict]
    answer: str
    tokens: int | None = None
    turns: int | None = None
    cost_usd: float | None = None


def run_eval(*, experiment: str, label: str, cases: list[dict] | str | Path, agent: Callable,
             models: list[str], repeats: int, tools: list[dict], harness: str,
             system_prompt: str | None = None, db: str | Path = "evals.db",
             check: Callable | None = None) -> dict:
    """Run agent on every model x repeat x case and save each (model, repeat) as one run.

    Returns:
        {"db": path, "models": {model: {"passed": n, "failed": n, "error": n}}}

    Raises:
        ValueError / RuntimeError: a bug in the developer's code (a bad case or setting, a bad
            AgentResult, a check that crashed, an async agent inside a running event loop).
            Nothing from that run is saved.
    """
    cases = _load_cases(cases)
    _check_settings(models, repeats)
    in_loop = _loop_is_running()
    if in_loop and (inspect.iscoroutinefunction(agent)
                    or inspect.iscoroutinefunction(getattr(agent, "__call__", None))):
        raise RuntimeError(ASYNC_IN_LOOP)
    counts = {model: {"passed": 0, "failed": 0, "error": 0} for model in models}

    # One event loop for the whole call. Not "with": that would start the loop now, which fails
    # inside a running loop. The loop starts on the first async agent call.
    runner = asyncio.Runner()
    try:
        _loop(runner, in_loop, cases, agent, models, repeats, check, counts,
              dict(db=db, experiment=experiment, harness=harness, label=label, tools=tools,
                   system_prompt=system_prompt, batch=new_id()))   # one batch per call
    finally:
        runner.close()

    for model, c in counts.items():
        print(f"{model}: {c['passed']} passed, {c['failed']} failed, {c['error']} error")
    return {"db": str(db), "models": counts}


def _loop(runner: asyncio.Runner, in_loop: bool, cases: list[dict], agent: Callable, models: list[str],
          repeats: int, check: Callable | None, counts: dict, run_args: dict) -> None:
    """Every model x repeat x case. Each (model, repeat) is one EvalLog run."""
    for model in models:
        for repeat in range(1, repeats + 1):
            prefix = f"[{model} · run {repeat}/{repeats}]"
            log = EvalLog(model=model, **run_args)
            verdicts = []
            try:
                for case in cases:
                    verdict = _run_case(log, case, agent, model, runner, in_loop, check, prefix)
                    verdicts.append(verdict)
                    counts[model][{"PASS": "passed", "FAIL": "failed", "ERROR": "error"}[verdict]] += 1
            except Exception:
                log.discard()
                raise
            finally:
                log.close()
            if verdicts and all(v == "ERROR" for v in verdicts):
                print(f"warning: every case in {model} run {repeat}/{repeats} is ERROR, check my_agent")


def _loop_is_running() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _check_settings(models: Any, repeats: Any) -> None:
    """models: a non-empty list of text. repeats: a whole number, 1 or more."""
    if not (isinstance(models, list) and models and all(isinstance(m, str) and m.strip() for m in models)):
        raise ValueError(f"'models' must be a non-empty list of model names, got {models!r}")
    if isinstance(repeats, bool) or not isinstance(repeats, int) or repeats < 1:
        raise ValueError(f"'repeats' must be a whole number, 1 or more, got {repeats!r}")


def _load_cases(cases: list[dict] | str | Path) -> list[dict]:
    """Read the cases (a list, or a cases.json path) and check every key before any agent call."""
    if isinstance(cases, str | Path):
        cases = json.loads(Path(cases).read_text(encoding="utf-8"))
    if not isinstance(cases, list):
        raise ValueError(f"'cases' must be a list of cases or a cases.json path, got {cases!r}")
    for n, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            raise ValueError(f"case #{n} must be a dict with {', '.join(CASE_KEYS)}, got {case!r}")
        name = case.get("case_id", f"#{n}")
        for key in CASE_KEYS:
            if key not in case:
                raise ValueError(f"case {name} has no '{key}' key")
        for key in ("case_id", "input"):
            if not isinstance(case[key], str) or not case[key].strip():
                raise ValueError(f"case {name}: '{key}' must be non-empty text, got {case[key]!r}")
        tools = case["expected_tools"]
        if not isinstance(tools, list) or not all(isinstance(t, str) and t for t in tools):
            raise ValueError(f"case {name}: 'expected_tools' must be a list of tool names, got {tools!r}")
    ids = [case["case_id"] for case in cases]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"case ids must be unique, these appear more than once: {', '.join(duplicates)}")
    return cases


def _run_case(log: EvalLog, case: dict, agent: Callable, model: str, runner: asyncio.Runner,
              in_loop: bool, check: Callable | None, prefix: str) -> str:
    """Run, clean, check and save one case. Return its verdict."""
    case_id = case["case_id"]
    start = time.perf_counter()
    try:
        result = agent(case["input"], model)
        if inspect.isawaitable(result):
            if in_loop:
                if inspect.iscoroutine(result):
                    result.close()
                raise _AsyncInLoop(ASYNC_IN_LOOP)
            result = runner.run(_await(result))
    except _AsyncInLoop:
        raise
    except Exception as e:  # a crash in the agent (maybe the network): ERROR, and the run goes on
        seconds = time.perf_counter() - start
        reason = f"{type(e).__name__}: {e}"
        log.error(case_id, case["input"], case["expected_tools"], reason=reason, seconds=seconds)
        print(f"{prefix} {case_id} ERROR {seconds:.1f} s — {_one_line(reason)}")
        return "ERROR"
    seconds = time.perf_counter() - start

    # From here on, any failure is a bug in the developer's code: the run stops.
    if not isinstance(result, AgentResult):
        raise ValueError(f"case {case_id}: my_agent must return an AgentResult, got {type(result).__name__}")
    calls, bad_json = _clean_calls(case_id, result.calls)
    result = dataclasses.replace(result, calls=calls)
    if bad_json is not None:   # the model cut off its args: FAIL, not a bug in the developer's code
        passed, reason = False, f"args not valid JSON: {bad_json[:80]}"
    elif check is None:
        passed, reason = _builtin_check(case, result)
    else:
        try:
            passed, reason = check(case, result)
        except Exception as e:
            raise RuntimeError(f"case {case_id}: check raised {type(e).__name__}: {e}") from e
    try:
        log.case(case_id, case["input"], case["expected_tools"], result.calls, passed=passed,
                 reason=reason, answer=result.answer, cost_usd=result.cost_usd,
                 tokens=result.tokens, turns=result.turns, seconds=seconds)
    except ValueError as e:
        raise ValueError(f"case {case_id}: {e}") from e

    verdict = "PASS" if passed else "FAIL"
    print(f"{prefix} {case_id} {verdict} {seconds:.1f} s" + ("" if passed else f" — {_one_line(reason)}"))
    return verdict


def _one_line(reason: str) -> str:
    """The reason for the console: its line breaks become " · ", so each case stays one line."""
    return reason.replace("\n", " · ")


async def _await(awaitable: Any) -> Any:
    return await awaitable


def _clean_calls(case_id: str, calls: Any) -> tuple[list[dict], str | None]:
    """Strip an mcp__<server>__ prefix from each tool name and parse args given as JSON text.
    Keep the optional "result" (what the tool returned) and "error" (True when the tool failed).

    Returns the cleaned calls, and the first args text that is not valid JSON (or None).
    A call with bad JSON text keeps that text as its args, so the saved list shows it.
    """
    if not isinstance(calls, list):
        raise ValueError(f"case {case_id}: AgentResult.calls must be a list, got {calls!r}")
    clean, bad_json = [], None
    for c in calls:
        if not (isinstance(c, dict) and isinstance(c.get("tool"), str) and c["tool"]):
            raise ValueError(f"case {case_id}: each call needs a 'tool' name, got {c!r}")
        tool = c["tool"]
        if tool.startswith("mcp__") and tool.count("__") >= 2:
            tool = tool.split("__", 2)[2]
        args = c.get("args") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                bad_json = args if bad_json is None else bad_json
                clean.append(_with_result({"tool": tool, "args": args}, c))
                continue
        if not isinstance(args, dict):
            raise ValueError(f"case {case_id}: call args must be a dict or JSON text of one, got {args!r}")
        clean.append(_with_result({"tool": tool, "args": args}, c))
    return clean, bad_json


def _with_result(clean: dict, call: dict) -> dict:
    """Add the call's optional result and error to its cleaned form.

    A result that is not JSON (an object, bytes) is saved as its text. A result longer than
    RESULT_LIMIT bytes is saved as its first RESULT_LIMIT bytes of JSON text, with
    "result_bytes" = its full size, so the page can say it was cut.
    """
    if "result" in call:
        text = json.dumps(call["result"], ensure_ascii=False, default=str)
        size = len(text.encode("utf-8"))
        if size > RESULT_LIMIT:
            clean["result"] = text.encode("utf-8")[:RESULT_LIMIT].decode("utf-8", errors="ignore")
            clean["result_bytes"] = size
        else:
            clean["result"] = json.loads(text)
    if call.get("error"):
        clean["error"] = True
    return clean


def _builtin_check(case: dict, result: AgentResult) -> tuple[bool, str]:
    """PASS when the set of called tool names equals the set of expected tools."""
    called = {c["tool"] for c in result.calls}
    expected = set(case["expected_tools"])
    if called == expected:
        return True, "All expected tools called" if expected else "No tool needed, none called"
    missing, extra = sorted(expected - called), sorted(called - expected)
    lines = [f"Missing tools: [{', '.join(missing)}]" if missing else "", f"Extra tools: [{', '.join(extra)}]" if extra else ""]
    return False, "\n".join(line for line in lines if line)
