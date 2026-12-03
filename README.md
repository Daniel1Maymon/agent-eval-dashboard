# agent-eval-dashboard

[![tests](https://github.com/Daniel1Maymon/agent-eval-dashboard/actions/workflows/tests.yml/badge.svg)](https://github.com/Daniel1Maymon/agent-eval-dashboard/actions/workflows/tests.yml)

Test your AI agent on a set of cases, many times each, and see on one page
what passes, what fails, and what is flaky — across models and changes.
Built-in check: did it call the right tools. Or write your own check.

A small, local alternative to the eval parts of promptfoo or Langfuse: no account, no server, no setup.

![Clicking a FLAKY cell opens a panel with each run: 2 runs pass, 1 run fails with a missing tool](https://raw.githubusercontent.com/Daniel1Maymon/agent-eval-dashboard/main/docs/demo.gif)

Lightweight, local and zero-dependency: only the Python standard library (Python 3.11 or newer). Built for tens of cases, a few models and a few repeats.

## Install

```
pip install agent-eval-dashboard
```

or, in a uv project:

```
uv add agent-eval-dashboard
```

To see the dashboard right away with made-up runs (no agent and no API key needed):

```
agent-eval-dashboard demo
```

## Quick start

A full real example, with a Claude Agent SDK agent: [`examples/claude-agent-sdk/`](examples/claude-agent-sdk/).

### 1. Your cases: `cases.json`

```json
[
  {"case_id": "c01", "input": "Where is my order 1003?", "expected_tools": ["get_order"]},
  {"case_id": "c02", "input": "Hi, how are you?", "expected_tools": []}
]
```

- `case_id`: a unique name for the case.
- `input`: the text your agent gets. The key is `input`, not `question`.
- `expected_tools`: the tools the agent should call. `[]` means "no tool fits", so calling nothing is right.
- Extra keys are fine. They are not saved, but your own check gets the whole case.
- You can also pass a Python list instead of a file path.

### 2. Your agent: `my_agent(input, model)`

It calls your own agent and returns an `AgentResult`. It can be a normal function or an `async def` function.

```python
from agent_eval_dashboard import AgentResult

def my_agent(input, model):
    out = run_my_agent(input, model)  # your own agent (a sketch: these fields are yours)
    return AgentResult(
        calls=[{"tool": t.name, "args": t.args} for t in out.tool_calls],  # required
        answer=out.text,                                                   # required
        tokens=out.input_tokens + out.output_tokens,                       # optional
        turns=out.turns,                                                   # optional
        # prices in $ per million tokens; see the provider's price page
        cost_usd=(out.input_tokens * 1.00 + out.output_tokens * 5.00) / 1_000_000,  # optional
    )
```

To try the library first, a stand-in that always returns the same thing:

```python
def my_agent(input, model):
    return AgentResult(calls=[{"tool": "get_order", "args": {"order_id": "1003"}}],
                       answer="Your order 1003 has shipped.", tokens=2040, turns=2, cost_usd=0.0021)
```

### 3. Run it: `run_eval`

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
    check=None,                                         # optional, None = the built-in check
)
```

```text
models=["haiku", "sonnet"], repeats=3, 2 cases

  haiku   run 1: c01 c02     sonnet  run 1: c01 c02
          run 2: c01 c02             run 2: c01 c02
          run 3: c01 c02             run 3: c01 c02

  = 6 runs, 12 cases saved in evals.db, all in ONE batch
```

It prints one line per case, then one line per model:

```text
[claude-haiku-5-5 · run 1/3] c01 PASS 3.2 s
[claude-haiku-5-5 · run 1/3] c02 FAIL 2.8 s — Extra tools: [get_order]
...
claude-haiku-5-5: 3 passed, 3 failed, 0 error
claude-sonnet-5-5: 3 passed, 3 failed, 0 error
```

It returns `{"db": "evals.db", "models": {"claude-haiku-5-5": {"passed": 3, "failed": 3, "error": 0}, ...}}`.

### 4. See it

```
agent-eval-dashboard evals.db
```

- Opens your browser at `http://localhost:8000` (or a free port if 8000 is busy). The real address is printed.
- **Refresh the browser to see new runs.** You can leave it running while `run_eval` works.
- Ctrl+C stops it.

| Flag | What it does |
|---|---|
| `--experiment exp03-tool-choice` | Show only that experiment. Without it: every run in the file. |
| `--no-browser` | Start the server, but do not open a browser. |
| `-o report.html` | No server. Write one offline HTML file instead. Double-click it; it needs no internet. |

## How it works

```text
 cases.json  +  my_agent(input, model)
        │
        ▼
 run_eval  ── runs every case × model × repeat
        │      calls your agent, times it, catches crashes,
        │      runs the check (built-in or yours)
        ▼
 EvalLog  ── writes evals.db
        │      one batch per run_eval call
        ▼
 agent-eval-dashboard evals.db  ── reads it, read-only
        │
        ▼
 the page
   ┌──────────────────┬──────────────────────────────────────┐
   │ run list         │ table: cases × models                │
   │ one entry per    │   c01   PASS    STABLE               │
   │ run_eval call,   │   c02   FAIL    FLAKY  ◀── click     │
   │ newest first     │   └─ panel: that model's runs        │
   └──────────────────┴──────────────────────────────────────┘
```

**What a box in the table says:**

| Runs of that model in this batch | Box |
|---|---|
| 1 run | `PASS` or `FAIL` |
| several, all passed | `STABLE` |
| several, some passed | `FLAKY` (with the count, for example `1/2`) |
| several, none passed | `ALWAYS FAILS` |
| it crashed | grey `ERROR`, left out of the pass rate |

- Under the word: averages, for example `2.0k tok · 1.5 turns · 3.5 s`.
- Above the table: one card per model with score, cost per run, tokens per run and average time per case.
- **Click a box** to see the input, the expected tools, and every run of that model: its calls (expected tools shown in green), PASS/FAIL with the reason, cost, tokens, turns, time and answer.

**A batch never mixes with another batch.** So `run_eval(repeats=1)` called 3 times gives 3 entries with `PASS`/`FAIL`, never `FLAKY`. To check stability, use `repeats=3` in one call.

## Architecture

```text
 src/agent_eval_dashboard/
   runner.py      run_eval + AgentResult: the loop, timing, crash handling,
                  cleaning the calls, the built-in check
   recorder.py    EvalLog: writes runs and cases into evals.db
   report.py      reads evals.db, groups runs into batches, works out every
                  word, score and average (all the logic)
   template.html  the page: plain HTML/CSS/JS, only draws, no logic
   server.py      the local server: one page at "/", made again on every refresh
   cli.py         the agent-eval-dashboard command: server, or -o file
```

**evals.db** has 2 tables:

```text
 runs   (one row per model × repeat)        cases  (one row per case, per run)
 ─────────────────────────────────          ─────────────────────────────────
 run_id      ◀──────────────────────────────  run_id
 batch_id    (one per run_eval call)          case_id, input, expected_tools
 created_at                                   called      (tool calls, JSON)
 experiment, model, label, harness            verdict     PASS / FAIL / ERROR
 system_prompt, tools (JSON)                  reason, answer
                                              cost_usd, tokens, turns, seconds
                                              saved_at    (for "last case saved … ago")
```

**The rules:**

- **Standard library only.** Installing it adds nothing else to your project.
- **The viewer never writes the file.** It opens `evals.db` read-only.
- **Localhost only.** The server listens on `127.0.0.1`, serves only `/`, and answers only `GET`.
- **The page is rebuilt on every refresh.** The server and the `-o` file show the exact same page.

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
- Others: work it out from tokens and your own prices, as in Quick start.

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

## FAQ

**What if something goes wrong in `run_eval`?**

| What happens | Result |
|---|---|
| A bad case or setting (missing key, duplicate `case_id`, empty `models`, `repeats` below 1) | Stops before any agent call. The message names the case or setting. |
| `my_agent` raises (for example a network error) | That case is `ERROR`, reason `"ExcType: message"`. The run goes on. |
| Args text is not valid JSON (the model cut off its output) | That case is `FAIL`, reason `args not valid JSON: ...`. The run goes on. |
| `my_agent` returns something that is not a valid `AgentResult` | Stops at once. The message names the case. |
| Your `check` raises | Stops at once. The message names the case. |
| Every case in a run is `ERROR` | Prints a warning: "check my_agent". |
| Ctrl+C | Stops. Cases finished so far are kept. |

When a run stops because of a bug in your code, nothing from that run is saved, so a half run never shows up on the page.

**Can I use it in Jupyter?** A normal (sync) agent works. An `async` agent inside an event loop that is already running is not supported yet: `run_eval` raises a clear error.

**My `evals.db` is old.** A file from before tokens, turns and seconds stops with "old evals.db, delete it". There is no migration. A file from before batches still works: its old runs are grouped into batches by experiment + label + harness.

**How do I compare 2 setups of the same model** (for example clear vs vague tool descriptions)? Call `run_eval` twice with 2 labels.

**What is not supported yet?**
- Grading answer text or an AI judge built in. Do it in your own `check=`.
- Per-agent detail for multi-agent workflows. A workflow is saved as one run, with all calls in one list.
- A built-in price table, or ready helpers for each agent framework.
- Hosting, logins, or history over months. Tools like Langfuse, Braintrust or LangSmith do that.

## Run the tests

```
uv run pytest
```
