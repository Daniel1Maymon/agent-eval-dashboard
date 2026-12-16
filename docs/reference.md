# Reference

[← Back to the README](../README.md)

## Your own check

Pass `check=` to decide PASS or FAIL yourself:

```python
def check(case, result):
    """case: the case dict, with any extra keys. result: the AgentResult, calls already cleaned."""
    called = [c["tool"] for c in result.calls]
    if called != case["expected_tools"]:
        return False, f"called {called}"
    if "1003" not in result.answer:
        return False, "answer has no order number"
    return True, "right tools, right answer"

run_eval(..., check=check)  # sketch: the other arguments as in Quick start
```

- It must return `(passed, reason)`: `passed` is `True` or `False`, `reason` is non-empty text.
- Use it for args, answer text, tool order, cost, or an AI judge.
- **The built-in check:** PASS when the set of called tool names equals the set of `expected_tools`. Order and duplicates are ignored. It does not look at the answer. Its reason is `All expected tools called`, `No tool needed, none called`, or for a FAIL `Missing tools: …` and/or `Extra tools: …`, one per line. The console prints a reason on one line, with ` · ` between its lines.

## Details for `my_agent`

**Tokens:** count every token read or written.
- Anthropic: `input_tokens + cache_creation_input_tokens + cache_read_input_tokens + output_tokens`.
- OpenAI / LangChain: `total_tokens`.

**Turns:** the number of model calls in the case.

**Cost:** shown only when you give it. There is no price table.
- Claude Agent SDK: `total_cost_usd` from the result message.
- Others: work it out from tokens and your own prices, as in the [Quick start](../README.md#quick-start).

**Tools:** each item in `tools` needs `name` and `description`. Add `shown_name` when the model sees a different name than the one your code runs.

**The calls get cleaned** before the check and before saving:
- An `mcp__<server>__` prefix is removed: `mcp__shop__get_order` is saved as `get_order`.
- Args given as JSON text are parsed: `'{"order_id": "1003"}'` becomes `{"order_id": "1003"}`.

## The other way in: `EvalLog` (your own loop)

Write the loop yourself. You run the agent, time it, and decide PASS or FAIL. One `EvalLog` is one run (one model, one pass over the cases).

```python
import time
from agent_eval_dashboard import EvalLog

log = EvalLog(db="evals.db", experiment="exp03-tool-choice", model="claude-haiku-5-5",
              harness="my-own-loop", label="clear tools",
              tools=[{"name": "get_order", "description": "Look up one order by its ID."}])

for case in cases:  # sketch: cases and run_my_agent are your own
    start = time.perf_counter()
    try:
        calls, answer = run_my_agent(case["input"])
        passed = {c["tool"] for c in calls} == set(case["expected_tools"])
        log.case(case["case_id"], case["input"], case["expected_tools"], calls,
                 passed=passed, reason="same as expected" if passed else "different tools",
                 answer=answer, seconds=time.perf_counter() - start)
    except Exception as e:
        log.error(case["case_id"], case["input"], case["expected_tools"],
                  reason=f"{type(e).__name__}: {e}", seconds=time.perf_counter() - start)

log.close()
```

- `log.case` also takes `cost_usd`, `tokens` and `turns`. All optional.
- `EvalLog` does not clean the calls. Pass real tool names and args as dicts.
- A missing or wrong value raises a `ValueError` at once, naming the value.
- **`batch=`:** each `EvalLog` is its own entry in the run list. To show several as one entry, give them the same text:

  ```python
  for model in MODELS:
      log = EvalLog(db="evals.db", ..., model=model, batch="my-batch-1")
  ```
- **`case_order=`:** the page shows the cases in the order you save them. If your loop runs cases at the same time, pass the list of every `case_id`, and the page shows them in that order:

  ```python
  log = EvalLog(db="evals.db", ..., case_order=[case["case_id"] for case in cases])
  ```
