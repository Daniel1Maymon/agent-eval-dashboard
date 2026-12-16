"""Tests for the runner (run_eval, AgentResult). Fake agents only: no network, no paid calls."""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
from pathlib import Path

import pytest

TOOLS = [{"name": "get_order", "description": "Look up one order."},
         {"name": "cancel_order", "description": "Cancel one order."}]

CASES = [
    {"case_id": "c01", "input": "Where is my order 1003?", "expected_tools": ["get_order"]},
    {"case_id": "c02", "input": "Cancel order 1004", "expected_tools": ["cancel_order"]},
    {"case_id": "c03", "input": "Hi, how are you?", "expected_tools": []},
    {"case_id": "c04", "input": "Where is 1005, then cancel it", "expected_tools": ["get_order", "cancel_order"]},
]
EXPECTED = {c["input"]: c["expected_tools"] for c in CASES}


def api():
    """Import inside each test, so a missing runner fails these tests only, not the other files."""
    from agent_eval_dashboard import AgentResult, run_eval

    return run_eval, AgentResult


def rows(db: Path, table: str) -> list[dict]:
    if not Path(db).exists():
        return []
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        found = [dict(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
    except sqlite3.OperationalError:   # no such table
        found = []
    conn.close()
    return found


def perfect_agent(AgentResult, seen: list | None = None):
    """A fake agent that calls exactly the expected tools."""

    def my_agent(input, model):
        if seen is not None:
            seen.append((input, model))
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    return my_agent


def one(run_eval, db: Path, agent, cases=None, **kwargs):
    """One model, one repeat, unless kwargs say otherwise."""
    args = dict(experiment="exp-t", label="clear", cases=cases if cases is not None else CASES,
                agent=agent, models=["m1"], repeats=1, tools=TOOLS, harness="fake", db=str(db))
    args.update(kwargs)
    return run_eval(**args)


def single_case(run_eval, AgentResult, db: Path, expected: list[str], calls: list[dict], **kwargs) -> dict:
    """Run one case with an agent that returns the given calls; return the saved cases row."""

    def my_agent(input, model):
        return AgentResult(calls=calls, answer="ok")

    one(run_eval, db, my_agent,
        cases=[{"case_id": "c01", "input": "q", "expected_tools": expected}], **kwargs)
    (row,) = rows(db, "cases")
    return row


def out_text(capsys) -> str:
    captured = capsys.readouterr()
    return captured.out + captured.err


PROGRESS = re.compile(r"^\[.+ · run \d+/\d+\] ")


# --- The run_eval loop ---------------------------------------------------------------------

def test_t22_runs_models_x_repeats_x_cases(db: Path) -> None:
    run_eval, AgentResult = api()
    one(run_eval, db, perfect_agent(AgentResult), models=["m1", "m2"], repeats=3,
        label="clear", harness="fake-harness", system_prompt="Be nice.")
    runs = rows(db, "runs")
    assert len(runs) == 6
    assert sorted(r["model"] for r in runs) == ["m1"] * 3 + ["m2"] * 3
    for r in runs:
        assert (r["label"], r["harness"], r["system_prompt"]) == ("clear", "fake-harness", "Be nice.")
        assert json.loads(r["tools"]) == [{**t, "shown_name": t["name"]} for t in TOOLS]
    assert len(rows(db, "cases")) == 24


@pytest.mark.parametrize("source", [
    pytest.param("list", id="T24-python-list"),
    pytest.param("json", id="T23-cases-json-path"),
    pytest.param("sync", id="T25-sync-agent"),
])
def test_t24_every_case_saved_from_list_or_json_path_with_sync_agent(
        db: Path, tmp_path: Path, source: str) -> None:
    run_eval, AgentResult = api()
    cases: object = CASES
    if source == "json":
        path = tmp_path / "cases.json"
        path.write_text(json.dumps(CASES), encoding="utf-8")
        cases = str(path)
    seen: list = []
    one(run_eval, db, perfect_agent(AgentResult, seen), cases=cases)

    assert [i for i, _ in seen] == [c["input"] for c in CASES]   # the sync agent ran once per case
    saved = rows(db, "cases")
    assert [(r["case_id"], r["input"], json.loads(r["expected_tools"])) for r in saved] == [
        (c["case_id"], c["input"], c["expected_tools"]) for c in CASES]
    assert all(r["verdict"] == "PASS" for r in saved)


def test_t26_async_agent_runs_through_asyncio_every_case_saved(db: Path) -> None:
    run_eval, AgentResult = api()
    awaited: list[str] = []

    async def my_agent(input, model):
        await asyncio.sleep(0)            # only runs if the library awaits the coroutine
        awaited.append(input)
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    one(run_eval, db, my_agent)
    assert awaited == [c["input"] for c in CASES]
    saved = rows(db, "cases")
    assert [r["case_id"] for r in saved] == ["c01", "c02", "c03", "c04"]
    assert all(r["verdict"] == "PASS" for r in saved)


def test_t54_progress_line_per_case_and_its_text(db: Path, capsys) -> None:
    run_eval, AgentResult = api()

    def my_agent(input, model):
        if input == "Cancel order 1004":
            return AgentResult(calls=[], answer="no")                # FAIL: missing cancel_order
        if input == "Hi, how are you?":
            raise TimeoutError("read timed out")                     # ERROR
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    one(run_eval, db, my_agent, cases=CASES[:3], models=["claude-haiku-5-5"], repeats=3)
    lines = out_text(capsys).splitlines()
    progress = [ln for ln in lines if PROGRESS.match(ln)]
    assert len(progress) == 9                                        # was T27: 3 cases x 3 repeats
    assert any(ln.startswith("[claude-haiku-5-5 · run 3/3] ") for ln in progress)
    p = re.escape("[claude-haiku-5-5 · run 1/3] ")
    assert any(re.fullmatch(p + r"c01 PASS \d+\.\d s", ln) for ln in lines), lines
    assert any(re.fullmatch(p + r"c02 FAIL \d+\.\d s — Missing tools: \[cancel_order\]", ln)
               for ln in lines), lines
    assert any(re.fullmatch(p + r"c03 ERROR \d+\.\d s — TimeoutError: read timed out", ln)
               for ln in lines), lines


def test_t54b_multi_line_reason_is_one_console_line_but_saved_with_its_line_breaks(db: Path, capsys) -> None:
    run_eval, AgentResult = api()
    row = single_case(run_eval, AgentResult, db, ["get_order"], [{"tool": "cancel_order", "args": {}}])
    assert row["reason"] == "Missing tools: [get_order]\nExtra tools: [cancel_order]"
    row_lines = [ln for ln in out_text(capsys).splitlines() if " c01 " in ln]
    assert len(row_lines) == 1 and row_lines[0].endswith(" — Missing tools: [get_order] · Extra tools: [cancel_order]"), row_lines


def test_t54c_custom_check_multi_line_reason_is_one_console_line(db: Path, capsys) -> None:
    run_eval, AgentResult = api()
    row = single_case(run_eval, AgentResult, db, ["get_order"], [], check=lambda case, result: (False, "a\nb"))
    assert row["reason"] == "a\nb"
    row_lines = [ln for ln in out_text(capsys).splitlines() if " c01 " in ln]
    assert len(row_lines) == 1 and row_lines[0].endswith(" — a · b"), row_lines


def test_t55_return_value_counts_per_model_and_db_and_prints_one_line_per_model(db: Path, capsys) -> None:
    run_eval, AgentResult = api()

    def my_agent(input, model):
        if input == "Hi, how are you?":
            raise RuntimeError("down")                               # c03: ERROR
        if input == "Cancel order 1004" and model == "beta":
            return AgentResult(calls=[], answer="no")                # c02 on beta: FAIL
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    result = one(run_eval, db, my_agent, models=["alpha", "beta"], repeats=2)
    assert set(result) == {"db", "models"}
    assert Path(result["db"]).resolve() == db.resolve()
    assert result["models"] == {
        "alpha": {"passed": 6, "failed": 0, "error": 2},
        "beta": {"passed": 4, "failed": 2, "error": 2},
    }

    lines = out_text(capsys).splitlines()
    last_progress = max(i for i, ln in enumerate(lines) if PROGRESS.match(ln))
    tail = lines[last_progress + 1:]
    assert len([ln for ln in tail if ln.startswith("alpha")]) == 1
    assert len([ln for ln in tail if ln.startswith("beta")]) == 1


def test_t56_case_with_question_stops_before_any_agent_call(db: Path) -> None:
    run_eval, AgentResult = api()
    seen: list = []
    bad = [CASES[0], {"case_id": "c02", "question": "Cancel order 1004", "expected_tools": ["cancel_order"]}]
    with pytest.raises(Exception) as e:
        one(run_eval, db, perfect_agent(AgentResult, seen), cases=bad)
    assert seen == []
    assert "c02" in str(e.value) and "input" in str(e.value)
    assert rows(db, "runs") == [] and rows(db, "cases") == []


# --- Crash rules ---------------------------------------------------------------------------

def test_t28_agent_raises_case_is_error_and_next_case_runs(db: Path) -> None:
    run_eval, AgentResult = api()

    def my_agent(input, model):
        if input == "Cancel order 1004":
            raise ValueError("boom")
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    one(run_eval, db, my_agent, cases=CASES[:3])
    saved = {r["case_id"]: r for r in rows(db, "cases")}
    assert saved["c02"]["verdict"] == "ERROR"
    assert saved["c02"]["reason"] == "ValueError: boom"
    assert saved["c02"]["seconds"] is not None
    assert saved["c03"]["verdict"] == "PASS"


@pytest.mark.parametrize("bad", [
    pytest.param("tuple", id="T29-tuple"),
    pytest.param("no-tool", id="T30-calls-item-without-tool"),
])
def test_t29_bad_return_stops_names_case_and_saves_nothing(db: Path, bad: str) -> None:
    run_eval, AgentResult = api()
    seen: list = []

    def my_agent(input, model):
        seen.append(input)
        if input == "Cancel order 1004":
            if bad == "tuple":
                return (["cancel_order"], "done")
            return AgentResult(calls=[{"args": {"order_id": "1004"}}], answer="done")   # no "tool"
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    with pytest.raises(Exception) as e:
        one(run_eval, db, my_agent, cases=CASES[:3])
    assert "c02" in str(e.value)
    assert "Hi, how are you?" not in seen      # stopped at once: c03 never ran
    assert rows(db, "runs") == [] and rows(db, "cases") == []


def test_t31_custom_check_raises_stops_names_case_and_saves_nothing(db: Path) -> None:
    run_eval, AgentResult = api()
    seen: list = []

    def broken_check(case, result):
        if case["case_id"] == "c02":
            raise RuntimeError("broken check")
        return True, "fine"

    with pytest.raises(Exception) as e:
        one(run_eval, db, perfect_agent(AgentResult, seen), cases=CASES[:3], check=broken_check)
    assert "c02" in str(e.value)
    assert "Hi, how are you?" not in seen
    assert rows(db, "runs") == [] and rows(db, "cases") == []


def test_t32_every_case_error_prints_check_my_agent(db: Path, capsys) -> None:
    run_eval, AgentResult = api()

    def my_agent(input, model):
        raise ConnectionError("no network")

    one(run_eval, db, my_agent)
    assert all(r["verdict"] == "ERROR" for r in rows(db, "cases"))
    assert "check my_agent" in out_text(capsys)


def test_t33_keyboard_interrupt_reaches_caller_and_saves_no_error_row(db: Path) -> None:
    run_eval, AgentResult = api()

    def my_agent(input, model):
        if input == "Cancel order 1004":
            raise KeyboardInterrupt
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    with pytest.raises(KeyboardInterrupt):
        one(run_eval, db, my_agent, cases=CASES[:3])
    assert len(rows(db, "runs")) == 1                                # the run row is kept
    saved = rows(db, "cases")
    assert [(r["case_id"], r["verdict"]) for r in saved] == [("c01", "PASS")]   # finished case kept
    assert all(r["verdict"] != "ERROR" for r in saved)


# --- Cleaning the calls --------------------------------------------------------------------

def test_t34_mcp_prefix_stripped_saved_and_checked(db: Path) -> None:
    run_eval, AgentResult = api()
    row = single_case(run_eval, AgentResult, db, ["get_order"],
                      [{"tool": "mcp__shop__get_order", "args": {"order_id": "1003"}}])
    assert json.loads(row["called"]) == [{"tool": "get_order", "args": {"order_id": "1003"}}]
    assert row["verdict"] == "PASS"


def test_t35_json_text_args_saved_as_dict(db: Path) -> None:
    run_eval, AgentResult = api()
    row = single_case(run_eval, AgentResult, db, ["get_order"],
                      [{"tool": "get_order", "args": '{"order_id": "1003"}'}])
    assert json.loads(row["called"]) == [{"tool": "get_order", "args": {"order_id": "1003"}}]


def test_t36_order_and_duplicates_kept_in_save_but_ignored_by_check(db: Path) -> None:
    run_eval, AgentResult = api()
    calls = [{"tool": "b", "args": {}}, {"tool": "a", "args": {"n": 1}}, {"tool": "a", "args": {"n": 2}}]
    row = single_case(run_eval, AgentResult, db, ["a", "b"], calls)
    assert json.loads(row["called"]) == calls
    assert row["verdict"] == "PASS"                                  # was T41



def test_t36b_tool_result_and_error_saved_and_given_to_check(db: Path) -> None:
    run_eval, AgentResult = api()
    got: list = []

    def my_check(case, result):
        got.append(result.calls)
        return True, "ok"

    calls = [{"tool": "get_order", "args": {"order_id": "1003"}, "result": {"status": "shipped"}},
             {"tool": "search_help", "args": {"query": "returns"}, "result": {"error": "down"}, "error": True}]
    row = single_case(run_eval, AgentResult, db, ["get_order", "search_help"], calls, check=my_check)
    assert json.loads(row["called"]) == calls
    assert got == [calls]


def test_t36c_no_result_saves_no_result_key(db: Path) -> None:
    run_eval, AgentResult = api()
    row = single_case(run_eval, AgentResult, db, ["get_order"],
                      [{"tool": "get_order", "args": {}, "error": False}])
    assert json.loads(row["called"]) == [{"tool": "get_order", "args": {}}]


def test_t36d_result_that_is_not_json_saved_as_text(db: Path) -> None:
    run_eval, AgentResult = api()
    row = single_case(run_eval, AgentResult, db, ["get_order"],
                      [{"tool": "get_order", "args": {}, "result": {"when": Path("a/b")}}])
    assert json.loads(row["called"])[0]["result"] == {"when": "a/b"}


def test_t36e_long_result_cut_and_its_full_size_saved(db: Path) -> None:
    from agent_eval_dashboard.runner import RESULT_LIMIT

    run_eval, AgentResult = api()
    big = "é" * RESULT_LIMIT   # 2 bytes each: twice the limit
    row = single_case(run_eval, AgentResult, db, ["get_order"],
                      [{"tool": "get_order", "args": {}, "result": big}])
    saved = json.loads(row["called"])[0]
    assert saved["result_bytes"] == len(json.dumps(big, ensure_ascii=False).encode("utf-8"))
    assert len(saved["result"].encode("utf-8")) <= RESULT_LIMIT
    assert json.dumps(big, ensure_ascii=False).startswith(saved["result"])

# --- The built-in check --------------------------------------------------------------------

@pytest.mark.parametrize("expected, called, verdict, reason", [
    pytest.param(["get_order"], ["get_order"], "PASS", "All expected tools called", id="T37-same"),
    pytest.param([], [], "PASS", "No tool needed, none called", id="T38-no-tool-is-right"),
    pytest.param(["get_order"], [], "FAIL", "Missing tools: [get_order]", id="T39-missing"),
    pytest.param(["get_order"], ["get_order", "cancel_order"], "FAIL", "Extra tools: [cancel_order]",
                 id="T40-extra"),
    pytest.param([], ["x"], "FAIL", "Extra tools: [x]", id="T40b-extra-when-none-expected"),
    pytest.param(["get_order", "a_tool"], ["cancel_order", "b_tool"], "FAIL",
                 "Missing tools: [a_tool, get_order]\nExtra tools: [b_tool, cancel_order]", id="T40c-missing-and-extra"),
])
def test_t37_built_in_check(db: Path, expected: list[str], called: list[str], verdict: str, reason: str) -> None:
    run_eval, AgentResult = api()
    row = single_case(run_eval, AgentResult, db, expected, [{"tool": t, "args": {}} for t in called])
    assert (row["verdict"], row["reason"]) == (verdict, reason)


def test_t42_custom_check_gets_cleaned_calls_and_its_false_is_fail(db: Path) -> None:
    run_eval, AgentResult = api()
    got: list = []

    def my_check(case, result):
        got.append(result.calls)
        return False, "wrong args"

    row = single_case(run_eval, AgentResult, db, ["get_order"],
                      [{"tool": "mcp__shop__get_order", "args": '{"order_id": "1003"}'}], check=my_check)
    assert got == [[{"tool": "get_order", "args": {"order_id": "1003"}}]]
    assert (row["verdict"], row["reason"]) == ("FAIL", "wrong args")


# --- Tokens, turns, time: saving -----------------------------------------------------------

def test_t43_run_eval_saves_tokens_turns_cost_answer_and_runner_seconds(db: Path) -> None:
    run_eval, AgentResult = api()

    def my_agent(input, model):
        time.sleep(0.2)
        return AgentResult(calls=[{"tool": "get_order", "args": {}}], answer="ok",
                           tokens=2040, turns=2, cost_usd=0.0021)

    one(run_eval, db, my_agent, cases=[CASES[0]])
    (row,) = rows(db, "cases")
    assert (row["tokens"], row["turns"], row["cost_usd"]) == (2040, 2, 0.0021)
    assert row["answer"] == "ok"
    assert row["seconds"] is not None and 0.15 <= row["seconds"] < 5


# --- From the code review ------------------------------------------------------------------

def test_t62_async_agent_uses_one_event_loop_for_the_whole_eval(db: Path) -> None:
    run_eval, AgentResult = api()
    loops: list = []   # keep the loop objects alive, so ids can't be reused

    async def my_agent(input, model):
        loops.append(asyncio.get_running_loop())
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    one(run_eval, db, my_agent, cases=CASES[:2], models=["alpha", "beta"], repeats=2)
    assert len(loops) == 8                       # 2 models x 2 repeats x 2 cases
    assert all(loop is loops[0] for loop in loops)


def test_t63_async_agent_inside_running_loop_raises_sync_agent_still_works(tmp_path: Path) -> None:
    run_eval, AgentResult = api()
    called: list = []

    async def async_agent(input, model):
        called.append(input)
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    async_db, sync_db = tmp_path / "async.db", tmp_path / "sync.db"

    async def main() -> None:
        with pytest.raises(Exception, match="running event loop"):
            one(run_eval, async_db, async_agent, cases=CASES[:2])
        one(run_eval, sync_db, perfect_agent(AgentResult), cases=CASES[:2])   # sync agent: fine

    asyncio.run(main())
    assert called == []
    assert rows(async_db, "runs") == [] and rows(async_db, "cases") == []
    assert [r["verdict"] for r in rows(sync_db, "cases")] == ["PASS", "PASS"]


@pytest.mark.parametrize("cases, kwargs", [
    pytest.param([{"case_id": "c01", "input": "Where is my order 1003?", "expected_tools": "get_order"}], {},
                 id="T64-expected_tools-string"),
    pytest.param([{"case_id": "c01", "input": 1003, "expected_tools": ["get_order"]}], {},
                 id="T64-input-not-string"),
    pytest.param([CASES[0], {**CASES[1], "case_id": "c01"}], {}, id="T64-duplicate-case_id"),
    pytest.param(CASES[:2], {"models": "haiku"}, id="T64-models-string"),
    pytest.param(CASES[:2], {"models": []}, id="T64-models-empty"),
    pytest.param(CASES[:2], {"repeats": 0}, id="T64-repeats-zero"),
    pytest.param(CASES[:2], {"concurrency": 0}, id="T64-concurrency-zero"),
    pytest.param(CASES[:2], {"concurrency": True}, id="T64-concurrency-bool"),
])
def test_t64_bad_arguments_stop_before_any_agent_call(db: Path, cases: list, kwargs: dict) -> None:
    run_eval, AgentResult = api()
    seen: list = []

    def my_agent(input, model):
        seen.append(input)
        return AgentResult(calls=[{"tool": "get_order", "args": {}}], answer="ok")

    with pytest.raises(Exception):
        one(run_eval, db, my_agent, cases=cases, **kwargs)
    assert seen == []
    assert rows(db, "runs") == [] and rows(db, "cases") == []


def test_t65_invalid_json_args_is_fail_but_non_dict_json_still_stops(tmp_path: Path) -> None:
    run_eval, AgentResult = api()

    def bad_text_agent(input, model):
        if input == "Where is my order 1003?":
            return AgentResult(calls=[{"tool": "get_order", "args": '{"order_id": "10'}], answer="ok")
        return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    db = tmp_path / "bad-text.db"
    one(run_eval, db, bad_text_agent, cases=CASES[:3])
    saved = {r["case_id"]: r for r in rows(db, "cases")}
    assert saved["c01"]["verdict"] == "FAIL"
    assert saved["c01"]["reason"].startswith("args not valid JSON:")
    assert (saved["c02"]["verdict"], saved["c03"]["verdict"]) == ("PASS", "PASS")

    def list_args_agent(input, model):
        return AgentResult(calls=[{"tool": "get_order", "args": "[1]"}], answer="ok")

    db2 = tmp_path / "list-args.db"
    with pytest.raises(Exception, match="c01"):
        one(run_eval, db2, list_args_agent, cases=CASES[:2])
    assert rows(db2, "runs") == [] and rows(db2, "cases") == []


def test_t66_object_with_async_call_works(db: Path) -> None:
    run_eval, AgentResult = api()

    class MyAgent:
        async def __call__(self, input, model):
            await asyncio.sleep(0)
            return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")

    one(run_eval, db, MyAgent(), cases=CASES[:2])
    assert [(r["case_id"], r["verdict"]) for r in rows(db, "cases")] == [("c01", "PASS"), ("c02", "PASS")]


def counting_agent(AgentResult, bad_input: str | None = None, error: Exception | None = None):
    """An async agent that records how many calls run together. bad_input raises error."""
    stats = {"now": 0, "most": 0}

    async def my_agent(input, model):
        stats["now"] += 1
        stats["most"] = max(stats["most"], stats["now"])
        try:
            await asyncio.sleep(0.01)
            if input == bad_input:
                raise error
            return AgentResult(calls=[{"tool": t, "args": {}} for t in EXPECTED[input]], answer="ok")
        finally:
            stats["now"] -= 1

    return my_agent, stats


@pytest.mark.parametrize("concurrency, most", [(1, 1), (3, 3), (100, 16)])
def test_t67_concurrency_is_the_most_cases_together_and_each_is_saved_once(
        db: Path, concurrency: int, most: int) -> None:
    run_eval, AgentResult = api()
    my_agent, stats = counting_agent(AgentResult)
    summary = one(run_eval, db, my_agent, models=["alpha", "beta"], repeats=2, concurrency=concurrency)
    assert stats["most"] == most                 # 2 models x 2 repeats x 4 cases = 16
    runs, cases = rows(db, "runs"), rows(db, "cases")
    assert [r["model"] for r in runs] == ["alpha", "alpha", "beta", "beta"]
    assert len({r["batch_id"] for r in runs}) == 1
    assert sorted((c["run_id"], c["case_id"]) for c in cases) == sorted(
        (r["run_id"], c["case_id"]) for r in runs for c in CASES)
    assert summary["models"]["alpha"] == {"passed": 8, "failed": 0, "error": 0}


def test_t68_one_crash_does_not_stop_the_cases_that_run_with_it(db: Path) -> None:
    run_eval, AgentResult = api()
    my_agent, _ = counting_agent(AgentResult, CASES[1]["input"], ConnectionError("down"))
    one(run_eval, db, my_agent, concurrency=4)
    assert {c["case_id"]: c["verdict"] for c in rows(db, "cases")} == {
        "c01": "PASS", "c02": "ERROR", "c03": "PASS", "c04": "PASS"}


def test_t69_bug_in_check_stops_the_other_cases_and_saves_nothing(db: Path) -> None:
    run_eval, AgentResult = api()
    my_agent, stats = counting_agent(AgentResult)

    def check(case, result):
        raise KeyError("oops")

    with pytest.raises(RuntimeError, match="check raised KeyError"):
        one(run_eval, db, my_agent, concurrency=2, check=check)
    assert stats["now"] == 0                     # no agent call is left behind
    assert rows(db, "runs") == [] and rows(db, "cases") == []


def test_t70_sync_agent_with_concurrency_runs_one_at_a_time_and_says_so(db: Path, capsys) -> None:
    run_eval, AgentResult = api()
    one(run_eval, db, perfect_agent(AgentResult), concurrency=5)
    assert [c["case_id"] for c in rows(db, "cases")] == ["c01", "c02", "c03", "c04"]
    assert "my_agent is not async" in out_text(capsys)


def test_t71_seconds_do_not_include_the_wait_for_a_place(db: Path) -> None:
    run_eval, AgentResult = api()

    async def my_agent(input, model):
        await asyncio.sleep(0.1)
        return AgentResult(calls=[], answer="ok")

    one(run_eval, db, my_agent, repeats=3, concurrency=2)   # the last case waits about 0.5 s
    assert all(c["seconds"] < 0.3 for c in rows(db, "cases"))


def test_t72_same_model_twice_with_concurrency_is_two_full_runs(db: Path) -> None:
    run_eval, AgentResult = api()
    my_agent, _ = counting_agent(AgentResult)
    one(run_eval, db, my_agent, models=["m1", "m1"], concurrency=3)
    runs, cases = rows(db, "runs"), rows(db, "cases")
    assert [sum(c["run_id"] == r["run_id"] for c in cases) for r in runs] == [4, 4]


def test_t73_bug_with_concurrency_keeps_the_finished_run_and_removes_the_other(db: Path) -> None:
    run_eval, AgentResult = api()
    my_agent, _ = counting_agent(AgentResult)
    checked: list = []

    def check(case, result):
        checked.append(case["case_id"])
        if len(checked) == 3:                    # the first case of the second run
            raise KeyError("oops")
        return True, "ok"

    with pytest.raises(RuntimeError):
        one(run_eval, db, my_agent, cases=CASES[:2], repeats=2, concurrency=2, check=check)
    assert len(rows(db, "runs")) == 1
    assert [c["case_id"] for c in rows(db, "cases")] == ["c01", "c02"]


def test_t74_page_shows_the_cases_in_the_order_of_the_list_not_of_the_finish(db: Path) -> None:
    from agent_eval_dashboard.report import build_report, load_runs

    run_eval, AgentResult = api()
    waits = {"c01": 0.06, "c02": 0.01, "c03": 0.03, "c04": 0.02}   # the first case is the slowest
    cases = [{**c, "input": c["case_id"], "expected_tools": []} for c in CASES]

    async def my_agent(input, model):
        await asyncio.sleep(waits[input])
        return AgentResult(calls=[], answer="ok")

    one(run_eval, db, my_agent, cases=cases, concurrency=4)
    assert [c["case_id"] for c in rows(db, "cases")] == ["c02", "c04", "c03", "c01"]   # saved when done
    shown = build_report(load_runs(db), title="t")["cases"]
    assert [c["case_id"] for c in shown] == ["c01", "c02", "c03", "c04"]


def test_t76_run_together_returns_only_after_the_other_tests_are_stopped() -> None:
    from agent_eval_dashboard.runner import _run_together

    running: set = set()

    async def run_one_test(test):
        running.add(test)
        try:
            await asyncio.sleep(0 if test == "bad" else 60)
            raise ValueError("a bug")
        finally:
            running.discard(test)

    async def main() -> None:
        with pytest.raises(ValueError, match="a bug"):
            await _run_together(["slow", "bad"], run_one_test, concurrency=2)
        assert running == set()   # "slow" is stopped here, not later

    asyncio.run(main())
