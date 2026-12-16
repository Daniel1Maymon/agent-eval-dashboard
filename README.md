# agent-eval-dashboard

[![tests](https://github.com/Daniel1Maymon/agent-eval-dashboard/actions/workflows/tests.yml/badge.svg)](https://github.com/Daniel1Maymon/agent-eval-dashboard/actions/workflows/tests.yml)
[![PyPI](https://img.shields.io/pypi/v/agent-eval-dashboard)](https://pypi.org/project/agent-eval-dashboard/)
[![Python](https://img.shields.io/pypi/pyversions/agent-eval-dashboard)](https://pypi.org/project/agent-eval-dashboard/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Daniel1Maymon/agent-eval-dashboard/blob/main/LICENSE)

Test your AI agent on a set of cases, many times each, and see on one page
what passes, what fails, and what is flaky — across models and changes.
Built-in check: did it call the right tools. Or write your own check.

A small, local alternative to the eval parts of promptfoo or Langfuse: no account, no server, no setup.

![Clicking a FLAKY cell opens a panel with each run: 2 runs pass, 1 run fails with a missing tool](https://raw.githubusercontent.com/Daniel1Maymon/agent-eval-dashboard/main/docs/demo.gif)

## Features

- **Finds flaky cases:** runs each case several times per model and marks it STABLE, FLAKY or ALWAYS FAILS.
- **Compares side by side:** models and prompts in columns, with score, cost, tokens and time for each.
- **Shows why it failed:** click a cell to see every run's tool calls, reason, answer, cost and time.
- **Compares 2 cells:** tick `compare` under 2 cells to see their runs next to each other, marked A and B.
- **Checks tool calls for you:** or pass your own check for args, answer text or an AI judge.
- **Local and zero-dependency:** only the Python standard library (Python 3.11 or newer), one SQLite file, no account, no server.

Built for tens of cases, a few models and a few repeats.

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

Full real examples, the same agent in 3 frameworks: [Claude Agent SDK](https://github.com/Daniel1Maymon/agent-eval-dashboard/blob/main/examples/claude-agent-sdk/), [OpenAI Agents SDK](https://github.com/Daniel1Maymon/agent-eval-dashboard/blob/main/examples/openai-agents-sdk/), [LangGraph](https://github.com/Daniel1Maymon/agent-eval-dashboard/blob/main/examples/langgraph/).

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

Optional: add what each tool returned, so the page shows an OUTPUT line under each call.
Add `"error": True` when the tool failed: its output shows in red. A result over 10 KB is cut when saved.

```python
calls=[{"tool": t.name, "args": t.args, "result": t.output, "error": t.failed} for t in out.tool_calls]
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
    concurrency=1,                                      # optional, how many cases run together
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

**Faster: `concurrency=5`** runs up to 5 cases at the same time. It needs an `async def` agent; a normal function still runs one case at a time. A higher number is faster, but the model provider can refuse calls. The page keeps the order of your cases.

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
- **Click a box** to see the input, the expected tools, and every run of that model: its calls (expected tools shown in green; with `result`, each call's input and output), PASS/FAIL with the reason, cost, tokens, turns, time and answer.

**A batch never mixes with another batch.** So `run_eval(repeats=1)` called 3 times gives 3 entries with `PASS`/`FAIL`, never `FLAKY`. To check stability, use `repeats=3` in one call.

## More

- [Your own check, `my_agent` details and `EvalLog` (your own loop)](https://github.com/Daniel1Maymon/agent-eval-dashboard/blob/main/docs/reference.md)
- [Architecture: the files and how they fit](https://github.com/Daniel1Maymon/agent-eval-dashboard/blob/main/docs/architecture.md)
- [FAQ](https://github.com/Daniel1Maymon/agent-eval-dashboard/blob/main/docs/faq.md)

## Run the tests

```
uv run pytest
```
