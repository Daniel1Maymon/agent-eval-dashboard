# agent-eval-dashboard

Test your AI agent on a set of cases, many times each, and see on one page
what passes, what fails, and what is flaky — across models and changes.
Built-in check: did it call the right tools. Or write your own check.

The page shows:

- **One row per case**, and **one column per model** (a model plus your label, for example `claude-haiku-5-5 · clear tools`).
- **One word per cell**: `STABLE` (all runs passed), `FLAKY` (some passed) or `ALWAYS FAILS` (none passed). With one run it says `PASS` or `FAIL`. A crashed case is a grey `ERROR` and is left out of the pass rate.
- **Averages under each word**: tokens · turns · time, for example `2.0k tok · 1.5 turns · 3.5 s`.
- **One card per model**: score (passed / judged), cost per run, tokens per run, and average time per case.
- **Click a row** to see the input, the tools given, the expected tools, and every run with its calls, reason and answer.

It uses only the Python standard library (Python 3.11 or newer). It is a learning tool for a small lab (tens of cases, a few models, a few repeats), not a production product.

## Install

It is not on PyPI yet. Install it from GitHub:

```
uv add git+https://github.com/Daniel1Maymon/agent-eval-dashboard
```

or

```
pip install git+https://github.com/Daniel1Maymon/agent-eval-dashboard
```

## Step 1: Write your cases

Save this as `cases.json`:

```json
[
  {"case_id": "c01", "input": "Where is my order 1003?", "expected_tools": ["get_order"]},
  {"case_id": "c02", "input": "Hi, how are you?", "expected_tools": []}
]
```

- `case_id`: a unique name for the case.
- `input`: the text your agent gets. The key is `input`, not `question`.
- `expected_tools`: the tools the agent should call. `[]` means "no tool fits", so calling nothing is the right answer.
- Extra keys are fine. They are not saved, but your own check gets the whole case (see "Your own check").

You can also pass the same list as a Python list instead of a file path.

## Step 2: Wrap your agent in `my_agent`

`my_agent(input, model)` calls your own agent and returns an `AgentResult`.
It can be a normal function or an `async def` function.

| Field | Required? | Example |
|---|---|---|
| `calls` | yes | `[{"tool": "get_order", "args": {"order_id": "1003"}}]` |
| `answer` | yes | `"Your order 1003 has shipped."` |
| `tokens` | no | `2040` (every token read or written in this case) |
| `turns` | no | `2` (the number of model calls in this case) |
| `cost_usd` | no | `0.0021` |

To try the library before you wire in a real agent, use this stand-in. It always returns the same result:

```python
from agent_eval_dashboard import AgentResult

def my_agent(input, model):  # stand-in: replace with your real agent
    return AgentResult(
        calls=[{"tool": "get_order", "args": {"order_id": "1003"}}],
        answer="Your order 1003 has shipped.",
        tokens=2040, turns=2, cost_usd=0.0021,
    )
```

A real one looks like this (a sketch: `run_my_agent` and its fields are your own code):

```python
def my_agent(input, model):
    out = run_my_agent(input, model)  # your own agent
    return AgentResult(
        calls=[{"tool": t.name, "args": t.args} for t in out.tool_calls],
        answer=out.text,
        tokens=out.input_tokens + out.output_tokens,
        turns=out.turns,
        # prices in $ per million tokens; see the provider's price page
        cost_usd=(out.input_tokens * 1.00 + out.output_tokens * 5.00) / 1_000_000,
    )
```

**Tokens:** count every token read or written.
- Anthropic: `input_tokens + cache_creation_input_tokens + cache_read_input_tokens + output_tokens`.
- OpenAI / LangChain: `total_tokens`.

**Cost:** the page shows cost only when you give it. There is no price table.
- Claude Agent SDK: use `total_cost_usd` from the result message.
- Others: work it out from tokens and your own prices, as in the sketch.

**The calls get cleaned** before the check and before saving:
- An `mcp__<server>__` prefix is removed from the tool name. `mcp__shop__get_order` is saved as `get_order`.
- Args given as JSON text are parsed into a dict. `'{"order_id": "1003"}'` becomes `{"order_id": "1003"}`.

## Step 3: Call `run_eval`

```python
from agent_eval_dashboard import run_eval

summary = run_eval(
    experiment="exp03-tool-choice",
    label="clear tools",
    cases="cases.json",
    agent=my_agent,
    models=["claude-haiku-5-5", "claude-sonnet-5-5"],
    repeats=3,
    tools=[{"name": "get_order", "description": "Look up one order by its ID."}],
    harness="claude-agent-sdk",
    system_prompt="You are a shop support assistant.",  # optional
    db="evals.db",                                      # optional, this is the default
)
print(summary)
```

What `models` and `repeats` mean:

```
run     = one model answering all cases once
repeats = runs per model

models=["haiku", "sonnet"], repeats=3

  haiku   run 1: c01 c02     sonnet  run 1: c01 c02
          run 2: c01 c02             run 2: c01 c02
          run 3: c01 c02             run 3: c01 c02

  = 6 runs, 12 cases saved in evals.db
```

- `tools`: the tools your agent has. Each item needs `name` and `description`. Add `shown_name` when the model sees a different name than the one your code runs.
- `harness`: free text that says what runs your agent, for example `claude-agent-sdk` or `langgraph`.
- To compare 2 setups of the same model (for example clear vs vague tool descriptions), call `run_eval` twice with 2 labels.

It prints one line per case, then one line per model:

```
[claude-haiku-5-5 · run 1/3] c01 PASS 3.2 s
[claude-haiku-5-5 · run 1/3] c02 FAIL 2.8 s — missing [], extra [get_order]
...
claude-haiku-5-5: 3 passed, 3 failed, 0 error
claude-sonnet-5-5: 3 passed, 3 failed, 0 error
```

It returns a summary dict with counts over all repeats:

```python
{"db": "evals.db",
 "models": {"claude-haiku-5-5": {"passed": 3, "failed": 3, "error": 0},
            "claude-sonnet-5-5": {"passed": 3, "failed": 3, "error": 0}}}
```

The built-in check: a case passes when the set of called tool names equals the set of `expected_tools`. Order and duplicate calls are ignored (the saved list keeps them). It does not look at the answer text.

## Step 4: Build the page

```
agent-eval-dashboard evals.db -o report.html
```

Add `--experiment exp03-tool-choice` to show only that experiment. Without it, the page shows every run in the file.

Double-click `report.html`. It needs no server and no internet.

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

run_eval(..., check=check)  # sketch: the other arguments as in Step 3
```

It must return `(passed, reason)`: `passed` is `True` or `False`, and `reason` is non-empty text.
Use it for args, answer text, tool order, cost, or an AI judge.

## When something goes wrong

| What happens | Result |
|---|---|
| A bad case or setting (missing key, duplicate `case_id`, empty `models`, `repeats` below 1) | Stops before any agent call. The message names the case or setting. |
| `my_agent` raises an exception (for example a network error) | That case is `ERROR` with the reason `"ExcType: message"`. The run goes on. |
| Args text is not valid JSON (the model cut off its output) | That case is `FAIL`, reason `args not valid JSON: ...`. The run goes on. |
| `my_agent` returns something that is not a valid `AgentResult` | Stops at once. The message names the case. |
| Your `check` raises | Stops at once. The message names the case. |
| Every case in a run is `ERROR` | Prints a warning: "check my_agent". |
| Ctrl+C | Stops. Cases finished so far are kept. |

When a run stops because of a bug in your code, nothing from that run is saved, so a half run never shows up on the page.

**Jupyter:** an `async` agent inside an event loop that is already running (Jupyter, async code) is not supported in v0.1. `run_eval` raises a clear error. A normal (sync) agent works there.

**Old file:** an `evals.db` made by an older version (before tokens, turns and seconds) stops with "old evals.db, delete it". There is no migration.

## The other way in: `EvalLog` (your own loop)

If you want to write the loop yourself, use `EvalLog`. You run the agent, time it, and decide PASS or FAIL. One `EvalLog` is one run (one model, one pass over the cases).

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

- `log.case` also takes `cost_usd`, `tokens` and `turns`. All of them are optional.
- `EvalLog` does not clean the calls. Pass real tool names and args as dicts.
- A missing or wrong value raises a `ValueError` at once, naming the value.

## Not supported yet

- Grading answer text or an AI judge built in. Do it in your own `check=`.
- Per-agent detail for multi-agent workflows. A multi-agent workflow is saved as one run, with all calls in one list.
- A built-in price table. `my_agent` gives `cost_usd`.
- Ready helpers for each agent framework.
- Hosting, a database server, logins, or history over months. Tools like Langfuse, Braintrust or LangSmith do that.
- PyPI. Install from GitHub for now.

## Run the tests

```
uv run pytest
```
