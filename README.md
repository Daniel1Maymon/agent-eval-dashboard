# agent-eval-dashboard

Turn your AI agent's test results into one HTML page that compares models.
You add a few lines to your test code, then run one command.

This is a learning tool for a small lab (tens of cases, a few models, a few repeats), not a production product.

## Works with

Works with any agent loop (Claude Agent SDK, LangGraph, OpenAI SDK, your own loop). Multi-agent workflows are logged as one run, without per-agent detail (yet).

The library does not run your agent and does not decide PASS or FAIL. You do that. It only saves the results and shows them.

## Step 1: Install

It is not on PyPI yet. Install it from its folder:

```
uv add --editable ../agent-eval-dashboard
```

or

```
pip install -e ../agent-eval-dashboard
```

It uses only the Python standard library, so it adds nothing else to your project.

## Step 2: Add the recorder to your test loop

The 3 parts marked `NEW` are the library. Everything else is your own code.
This snippet runs as it is (a 1-case list and a stand-in agent), so you can try it before you wire in a real agent.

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

Notes:

- `passed` must be `True` or `False`. You decide it; the recorder only stores it.
- Each `tools` item needs `name` and `description`. `shown_name` is optional: use it when the model sees a different name than the one your code runs (it defaults to `name`).
- Tool names in `expected_tools` and `called` are always the real names.
- Why `f"{type(e).__name__}: {e}"`: `str(TimeoutError())` is empty, and the recorder rejects an empty reason.
- A missing or wrong value raises a `ValueError` at once, naming the value. Bad data never gets into the file.
- All runs go into the same SQLite file. Each case is saved at once, so a killed run keeps the cases it finished.

## Step 3: Build the page

```
agent-eval-dashboard evals.db --experiment exp03-tool-choice -o report.html
```

`--experiment` picks which runs to show. Leave it out to show every run in the file.

## Step 4: Open the page

Double-click `report.html`. It needs no server and no internet.

Click a row to open the details for that case right under it: the input, the tools given, the expected tools, and every run of every setup.

## What the cell words mean

A column is one setup: a model plus a label, for example `claude-haiku-5-5 · clear tools`.

- **PASS**: 1 run, and it passed.
- **FAIL**: 1 run, and it failed.
- **STABLE**: several runs, all passed.
- **FLAKY**: several runs, some passed.
- **ALWAYS FAILS**: several runs, none passed.
- **ERROR** (grey): the case crashed. It is left out of the pass rate, because a network error is not the model's fault.

## Run the tests

```
uv run pytest
```
