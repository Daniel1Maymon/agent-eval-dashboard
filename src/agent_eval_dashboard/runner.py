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

COUNT_KEYS = {"PASS": "passed", "FAIL": "failed", "ERROR": "error"}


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
             check: Callable | None = None, concurrency: int = 1) -> dict:
    """Run agent on every model x repeat x case and save each (model, repeat) as one run.

    concurrency: how many cases may run together. Only an async agent can run more than one.

    Returns:
        {"db": path, "models": {model: {"passed": n, "failed": n, "error": n}}}

    Raises:
        ValueError / RuntimeError: a bug in the developer's code (a bad case or setting, a bad
            AgentResult, a check that crashed, an async agent inside a running event loop).
            Nothing from that run is saved.
    """
    cases = _load_cases(cases)
    _check_settings(models, repeats, concurrency)
    in_loop = _loop_is_running()
    is_async = (inspect.iscoroutinefunction(agent)
                or inspect.iscoroutinefunction(getattr(agent, "__call__", None)))
    if in_loop and is_async:
        raise RuntimeError(ASYNC_IN_LOOP)
    counts = {model: {"passed": 0, "failed": 0, "error": 0} for model in models}

    # One event loop for the whole call. Not "with": that would start the loop now, which fails
    # inside a running loop. The loop starts on the first async agent call.
    runner = asyncio.Runner()
    run_args = dict(db=db, experiment=experiment, harness=harness, label=label, tools=tools,
                    system_prompt=system_prompt, batch=new_id(),   # one batch per call
                    case_order=[case["case_id"] for case in cases])
    if concurrency > 1 and not is_async:
        print(f"note: my_agent is not async, so cases run one at a time (concurrency={concurrency} is ignored)")
    try:
        if concurrency > 1 and is_async:
            runner.run(_eval_together(cases, agent, models, repeats, check, counts, run_args, concurrency))
        else:
            _loop(runner, in_loop, cases, agent, models, repeats, check, counts, run_args)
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
                    counts[model][COUNT_KEYS[verdict]] += 1
            except Exception:
                log.discard()
                raise
            finally:
                log.close()
            _warn_if_all_error(verdicts, model, repeat, repeats)


async def _run_together(tests: list, run_one_test: Callable, concurrency: int) -> None:
    """Run all the tests, but never more than `concurrency` at the same time."""
    free_places: asyncio.Semaphore = asyncio.Semaphore(value=concurrency)

    async def wait_for_a_place_and_run(test: Any) -> None:
        async with free_places:
            await run_one_test(test)

    started: list[asyncio.Task] = [asyncio.create_task(wait_for_a_place_and_run(test)) for test in tests]
    try:
        await asyncio.gather(*started)
    finally:
        await _stop(started)


async def _stop(started: list[asyncio.Task]) -> None:
    """Stop the tests that still run. After a normal end there are none."""
    for task in started:
        task.cancel()
    await asyncio.gather(*started, return_exceptions=True)


async def _eval_together(cases: list[dict], agent: Callable, models: list[str], repeats: int,
                         check: Callable | None, counts: dict, run_args: dict, concurrency: int) -> None:
    """Like _loop, but the cases run together. One thread does all the saves, so they never overlap."""
    runs = [_Run(model, repeat, repeats, len(cases), run_args)
            for model in models for repeat in range(1, repeats + 1)]
    tests = [(run, case) for run in runs for case in cases]

    async def run_one_test(test: tuple[_Run, dict]) -> None:
        run, case = test
        verdict = await _run_case_async(run.open_log(), case, agent, run.model, check, run.prefix)
        counts[run.model][COUNT_KEYS[verdict]] += 1
        run.add(verdict)

    try:
        await _run_together(tests, run_one_test, concurrency)
    except Exception:   # a bug in the developer's code
        for run in runs:
            run.discard_if_not_finished()
        raise
    finally:
        for run in runs:
            run.close()


class _Run:
    """One model and one repeat: its log in evals.db and its verdicts."""

    def __init__(self, model: str, repeat: int, repeats: int, case_count: int, run_args: dict) -> None:
        self.model = model
        self.repeat = repeat
        self.repeats = repeats
        self.case_count = case_count
        self.run_args = run_args
        self.prefix = f"[{model} · run {repeat}/{repeats}]"
        self.log: EvalLog | None = None
        self.verdicts: list[str] = []

    def open_log(self) -> EvalLog:
        """The log of this run. The first case creates it."""
        if self.log is None:
            self.log = EvalLog(model=self.model, **self.run_args)
        return self.log

    def add(self, verdict: str) -> None:
        self.verdicts.append(verdict)
        if self.is_finished():
            _warn_if_all_error(self.verdicts, self.model, self.repeat, self.repeats)

    def is_finished(self) -> bool:
        return len(self.verdicts) == self.case_count

    def discard_if_not_finished(self) -> None:
        if self.log is not None and not self.is_finished():
            self.log.discard()

    def close(self) -> None:
        if self.log is not None:
            self.log.close()


def _warn_if_all_error(verdicts: list[str], model: str, repeat: int, repeats: int) -> None:
    if verdicts and all(v == "ERROR" for v in verdicts):
        print(f"warning: every case in {model} run {repeat}/{repeats} is ERROR, check my_agent")


def _loop_is_running() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _check_settings(models: Any, repeats: Any, concurrency: Any) -> None:
    """models: a non-empty list of text. repeats and concurrency: a whole number, 1 or more."""
    if not (isinstance(models, list) and models and all(isinstance(m, str) and m.strip() for m in models)):
        raise ValueError(f"'models' must be a non-empty list of model names, got {models!r}")
    for name, value in (("repeats", repeats), ("concurrency", concurrency)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"'{name}' must be a whole number, 1 or more, got {value!r}")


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
        return _save_crash(log, case, e, time.perf_counter() - start, prefix)
    return _check_and_save(log, case, result, time.perf_counter() - start, check, prefix)


async def _run_case_async(log: EvalLog, case: dict, agent: Callable, model: str,
                          check: Callable | None, prefix: str) -> str:
    """Like _run_case, for an async agent. Other cases can run during the await."""
    start = time.perf_counter()
    try:
        result = await agent(case["input"], model)
    except Exception as e:
        return _save_crash(log, case, e, time.perf_counter() - start, prefix)
    return _check_and_save(log, case, result, time.perf_counter() - start, check, prefix)


def _save_crash(log: EvalLog, case: dict, e: Exception, seconds: float, prefix: str) -> str:
    """The agent crashed: save the case as ERROR."""
    reason = f"{type(e).__name__}: {e}"
    log.error(case["case_id"], case["input"], case["expected_tools"], reason=reason, seconds=seconds)
    print(f"{prefix} {case['case_id']} ERROR {seconds:.1f} s — {_one_line(reason)}")
    return "ERROR"


def _check_and_save(log: EvalLog, case: dict, result: Any, seconds: float, check: Callable | None,
                    prefix: str) -> str:
    """The agent answered: clean, check and save the case. Return PASS or FAIL."""
    case_id = case["case_id"]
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
