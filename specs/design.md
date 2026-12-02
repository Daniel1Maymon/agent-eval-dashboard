# agent-eval-dashboard: Design

> Date: 2026-12-02 · Status: draft, waiting for review
> Read time: about 15 minutes. Each section stands on its own.

---

## 1. The idea in 3 lines

- You test an AI agent on some cases, for example "Where is my order 1003?".
- This library runs your agent on those cases and turns the results into **one web page** that compares models.
- You write **a small `my_agent` function** and call **`run_eval`** once. Then you run **one command**.

---

## 2. Words used in this doc

- **Case:** one test question, plus the tools we expect the agent to use.
  - Example: "Where is my order 1003?" → expect `get_order`.
  - `expected_tools: []` means "no tool fits". Calling nothing is the right answer.
- **Run:** one pass over all the cases, with one model.
- **Setup:** a model + a label.
  - Example: "haiku · clear tools" and "haiku · vague tools" are 2 setups.
- **Repeat:** running the same setup again, to check that it's stable.
- **Harness:** the code that runs the agent.
  - Examples: Claude Agent SDK, LangGraph, OpenAI Agents SDK, a plain API loop.
- **`my_agent`:** a small function you write (about 10 lines). It calls your own agent and returns an `AgentResult`.
- **`AgentResult`:** what `my_agent` returns: the tools called, the answer, and (optional) tokens, turns and cost.
- **Check:** the code that decides PASS or FAIL for one case. There is a built-in one, and you can pass your own.
- **Tokens:** every token the model read or wrote in one case.
- **Turns:** the number of model calls in one case.
- **SQLite:** a database that lives in one normal file, for example `evals.db`. Python has it built in, so there's nothing to install.

---

## 3. What the library does and does NOT do

**It does:**
- Run the loop for you: every model × every repeat × every case (`run_eval`).
- Time each case, catch crashes, and decide PASS or FAIL with the built-in check.
- Save your results in one SQLite file.
- Turn that file into one HTML page.

**It does NOT:**
- Know your agent or your framework. You write `my_agent`, a small wrapper around your own agent.
- Ship helper functions for each framework. The `examples/` folder shows how instead.
- Grade the answer text. If you want that, pass your own `check=`.
- Care which harness you use.
- Show per-agent detail for multi-agent workflows (yet). A multi-agent workflow is logged as **one run**: one input, one PASS/FAIL, and all tool calls in one list.

**Why:** the library stays small, and anyone can use it with any agent.

**Scale: a learning tool, not a production product.**
- It's made for a small lab: tens of cases, a few models, a few repeats.
- It is NOT made for company scale: thousands of cases, shared storage, history over months, logins.
- **Why:** tools for company scale already exist (Langfuse, Braintrust, LangSmith, Inspect AI). Building our own would take months.
- **Later:** one future experiment plugs Exp 03 into one of those tools, to learn how companies do it.

---

## 4. How a developer uses it (4 steps)

### Step 1: Install

```
pip install agent-eval-dashboard
```

For now we install it from its folder. It isn't on PyPI yet.

### Step 2: Write cases, write `my_agent`, call `run_eval`

**2a. The cases.** A `cases.json` path, or a Python list. Each case has 3 keys: `case_id`, `input`, `expected_tools`.

```python
cases = [
    {"case_id": "c01", "input": "Where is my order 1003?", "expected_tools": ["get_order"]},
    {"case_id": "c02", "input": "Hi, how are you?",        "expected_tools": []},  # no tool fits
]
# or: cases = "cases.json"
```

- The key is `input`, not `question`.

**2b. `my_agent(input, model)`.** About 10 lines around your own agent. It can be a normal function or an `async` one.

```python
from agent_eval_dashboard import AgentResult

def my_agent(input, model):
    out = run_my_agent(input, model)                 # your own agent
    return AgentResult(
        calls=[{"tool": t.name, "args": t.args} for t in out.tool_calls],  # required
        answer=out.text,                             # required
        tokens=out.tokens, turns=out.turns,          # optional
        cost_usd=out.cost,                           # optional
    )
```

**2c. Call `run_eval` once per setup label.**

```python
from agent_eval_dashboard import run_eval

run_eval(
    experiment="exp03-tool-choice",
    label="clear tools",
    cases=cases,
    agent=my_agent,
    models=["claude-haiku-5-5"],       # list more models to compare them
    repeats=3,
    tools=[{"name": "get_order", "description": "Look up one order by its ID."}],
    harness="claude-agent-sdk",
    system_prompt=SYSTEM_PROMPT,       # optional, default None
    db="evals.db",                     # default "evals.db"
    check=None,                        # default: the built-in check
)
```

- Models and repeats are set in Python only. There are no command-line flags for them.
- To compare 2 setups (for example clear vs vague tools), call `run_eval` twice with 2 labels.

**What `run_eval` does:**
- It loops models × repeats × cases. Each (model, repeat) is one run in `evals.db`.
- For each case it:
  1. times the run,
  2. calls `my_agent` and catches crashes,
  3. cleans the calls (see 5.2),
  4. runs the check,
  5. saves the result,
  6. prints one progress line.
- Before the first agent call, it checks every case. A case without `case_id`, `input` or `expected_tools` (for example one that uses `question`) stops the run at once. The message names the case and the missing key.
- At the end it prints one line per model and returns a summary dict.

**The progress line** (one per case):

```
[claude-haiku-5-5 · run 1/3] c01 PASS 3.2 s
[claude-haiku-5-5 · run 1/3] c02 FAIL 2.8 s — missing [get_order], extra []
[claude-haiku-5-5 · run 1/3] c03 ERROR 0.4 s — TimeoutError: read timed out
```

- FAIL adds ` — <reason>`. ERROR adds ` — <ExcType: msg>`.

**The summary dict** (returned, and printed as one line per model):

```python
{
    "db": "evals.db",
    "models": {
        "claude-haiku-5-5": {"passed": 25, "failed": 4, "error": 1},
    },
}
```

- `"db"`: the path of the file.
- `"models"`: one key per model, with counts over all its repeats.

### Step 3: Build the page

```
agent-eval-dashboard evals.db --experiment exp03-tool-choice -o report.html
```

`--experiment` picks which runs to show. Leave it out to show every run in the file.

### Step 4: Open the page

Double-click `report.html`. It needs no server and no internet.

### The other way in: `EvalLog` (your own loop)

`run_eval` is the main way in. If you want to write the loop yourself, use `EvalLog`. The README explains both ways.

```python
import time
from agent_eval_dashboard import EvalLog

log = EvalLog(db="evals.db", experiment="exp03-tool-choice", model="claude-haiku-5-5",
              harness="claude-agent-sdk", label="clear tools",
              system_prompt=SYSTEM_PROMPT, tools=TOOLS)

for case in cases:
    start = time.perf_counter()                       # your own timer
    try:
        calls, answer, tokens, turns = run_my_agent(case["input"])  # your code
        passed = {c["tool"] for c in calls} == set(case["expected_tools"])  # your check
        log.case(case["case_id"], case["input"], case["expected_tools"], calls,
                 passed=passed, reason="same as expected" if passed else "different tools",
                 answer=answer, tokens=tokens, turns=turns,
                 seconds=time.perf_counter() - start)
    except Exception as e:
        log.error(case["case_id"], case["input"], case["expected_tools"],
                  reason=f"{type(e).__name__}: {e}", seconds=time.perf_counter() - start)

log.close()
```

- With `EvalLog` you decide PASS or FAIL, and the seconds come from your own timer.
- `tokens`, `turns` and `seconds` are optional on `log.case`. `seconds` is optional on `log.error`.

### What the README must say

- **The 4 short steps**, now built around `run_eval`.
- **How to write `my_agent`**, with a link to `examples/`.
- **How to count tokens** (every token read or written):
  - Anthropic: `input_tokens + cache_creation_input_tokens + cache_read_input_tokens + output_tokens`.
  - OpenAI / LangChain: `total_tokens`.
- **Turns** = the number of model calls.
- **Jupyter / async code:** calling `run_eval` with an **async** agent inside an event loop that is already running is not supported in v0.1. It raises a clear error. A sync agent works there.
- **The `mcp__` note:** the library strips an `mcp__<server>__` prefix from tool names. So a tool that is really named `mcp__x__y` is saved as `y`.
- **Cost:** shown only when `my_agent` gives it. There is no price table. Tokens are the fair comparison across models.
- **Fill tokens AND cost whenever you can.** The README's `my_agent` example fills `cost_usd`:
  - Claude Agent SDK: `cost_usd = total_cost_usd` from the result message.
  - Others: work it out from input and output tokens with your own prices. That's 2 lines, with a comment that points to the provider's price page:

    ```python
    # prices in $ per million tokens; see the provider's price page
    IN_PRICE, OUT_PRICE = 1.00, 5.00
    cost_usd = (input_tokens * IN_PRICE + output_tokens * OUT_PRICE) / 1_000_000
    ```

---

## 5. What we build: 4 parts

### Part 1: The recorder

- **File:** `recorder.py`
- **Job:** the `EvalLog` class. It saves each run and each case into the SQLite file.
- **Why:** developers never touch the database themselves.

### Part 2: The runner

- **File:** `runner.py`
- **Job:** `run_eval` and `AgentResult`. It runs the loop, cleans the calls, runs the check, and saves each case through `EvalLog`.
- **Why:** most developers want to write their agent wrapper, not the loop, the timer and the crash handling.

### Part 3: The page maker

- **Files:** `report.py` and `cli.py`
- **Job:** it reads the runs from the SQLite file, groups them by setup, and writes the HTML page.
- **Why:** this is the command from Step 3.

### Part 4: The page

- **File:** `template.html`
- **Job:** the page you see. The page maker puts the data inside it.
- **Rule:** plain HTML, CSS and JavaScript. No framework, no build step.

**Rule: the folder stands on its own.**
- `agent-eval-dashboard/` never imports anything from the lab repo, and has no lab-specific names or paths.
- **Why:** it will move to its own open-source GitHub repo. The move should be a plain folder copy.

**One more rule for all parts:** use only the Python standard library (`sqlite3`, `asyncio`, `inspect` and `json` are part of it). It needs Python 3.11 or newer.
**Why:** `pip install` adds nothing else to the developer's project.

**`examples/` is not part of the library.**
- It holds ready `my_agent` files for 4 harnesses (see section 12).
- The library never imports them, and they add no dependencies.

---

### How the parts connect (architecture)

Data moves in one direction:

```
 YOUR code                         THE LIBRARY
 ─────────                         ─────────────────────────────────────────────
 cases + my_agent  ──run_eval──▶  1. runner.py   (run_eval)
 (wraps your agent)                   loop models × repeats × cases
                                      time, catch crashes, clean calls, check
                                      │ log.case() / log.error()
                                      ▼
 (or your own loop ──calls──▶)    2. recorder.py  (EvalLog)
                                      │ writes rows
                                      ▼
                                  3. evals.db  (SQLite: tables runs + cases)
                                      │ read
                                      ▼
                                  4. report.py   all the logic:
                                     load_runs()     → rows for one experiment
                                     build_report()  → setups, cell words,
                                                       pass rate, cost, tokens,
                                                       time, warnings
                                      │ one Python dict ("report data")
                                      ▼
                                  5. template.html   only draws, no logic
                                      │
                                      ▼
                                     report.html   (one file, data inside)

  cli.py = the command that runs 4 + 5.
```

**4 rules behind this shape:**

1. **A clear line between your code and the library.**
   - Your code knows your agent (`my_agent`). The library runs the loop, checks, saves and shows.
   - **Why:** it works with any harness.
2. **Each part talks to the next through one agreed shape.**
   - Your code → runner: `AgentResult`. Runner → recorder: `EvalLog`. Recorder → report: the 2 database tables. Report → page: the report data dict.
   - **Why:** you can change the inside of one part without breaking the others.
3. **All logic in Python. The page only draws.**
   - **Why:** every rule gets a plain pytest test.
4. **Standard library only, and the output is a static file.**
   - **Why:** nothing extra to install, and no server.

**Example: adding something later**
- **An AI judge:** goes in your own `check=` function. It just returns the verdict, so the library doesn't change.

---

### 5.1 `AgentResult`

| Field | Required? | Example |
|---|---|---|
| `calls` | yes | `[{"tool": "get_order", "args": {"order_id": "1003"}}]` |
| `answer` | yes | `Your order 1003 has shipped.` |
| `tokens` | no | `2040` |
| `turns` | no | `2` |
| `cost_usd` | no | `0.0021` |

- `calls` is a list of `{"tool": name, "args": dict}`.
- The order and any duplicate calls are kept as given.
- AgentResult does not validate when built; run_eval validates the returned object.

### 5.2 Cleaning the calls

Before the check and before saving, the library cleans each call:

- **Strip an `mcp__<server>__` prefix** from the tool name.
  - Example: `mcp__shop__get_order` → `get_order`.
  - **Why:** the Claude Agent SDK adds this prefix.
- **Parse args given as JSON text** into a dict.
  - Example: `'{"order_id": "1003"}'` → `{"order_id": "1003"}`.
  - **Why:** the OpenAI Agents SDK gives args as JSON text.
  - Args text that is **not valid JSON** → that case is FAIL with the reason `args not valid JSON: <first 80 chars>`. The run goes on.
    - **Why:** the model cut off its output. That's the model's fault, not a bug in your code.
  - Args that parse but are **not a dict** (for example `[1, 2]`) → the run stops, the same as a bad `AgentResult` (see 5.4).

### 5.3 The built-in check

- **PASS** if `set(called tool names) == set(expected_tools)`.
- This one rule covers 3 things:
  1. The right tools were called.
  2. "No tool" can be right: expected `[]` and called `[]` is PASS.
  3. An extra call fails.
- Order and duplicate calls are **ignored on purpose**. The saved list still keeps them, so your own check can look at them.
- **Reasons:**
  - PASS: `same as expected`.
  - FAIL: `missing [..], extra [..]`.

**Your own check:** pass `check=fn`.
- `fn(case, result) -> (passed: bool, reason: str)`
- `result` is the `AgentResult` with the calls **already cleaned** (prefix stripped, args parsed).
- Use it for args, answer text, cost, tool order, and so on.

### 5.4 When something goes wrong in `run_eval`

| What happens | Result |
|---|---|
| A bad case or setting (missing key, wrong type, duplicate `case_id`, bad `models` or `repeats`; see section 7) | The run **stops before any agent call**. The message names the case or setting. |
| `my_agent` raises an `Exception` | That case is **ERROR**, with its seconds and the reason `"ExcType: message"`. The run goes on to the next case. |
| A call's args text is not valid JSON | That case is **FAIL**, reason `args not valid JSON: <first 80 chars>`. The run goes on. |
| `my_agent` returns something that is not a valid `AgentResult` (this includes args that parse but are not a dict) | The run **stops at once**, with a clear message that names the case. |
| Your `check` raises | The run **stops at once**, with a clear message that names the case. |
| Every case in a run is ERROR | A warning is printed: "check my_agent". |
| `KeyboardInterrupt` (Ctrl+C) | Everything stops. The cases finished so far are kept. |

- **Why the difference:** a crash inside your agent may be a network error, so the run goes on. A bad return value or a broken check is a bug in your code, and every case would hit it, so the run stops.
- **A developer bug saves nothing from that run.** When the run stops for a bad `AgentResult`, a check crash, a bad case or setting, or an async agent inside a running loop, there is no `runs` row and no `cases` rows from that run.
  - **Why:** a half-saved run would show up on the page as a real result.
- ERROR is grey and left out of the pass rate (see 8.1).

### 5.5 Async agents

- The library calls `agent(input, model)`. If the return value is awaitable, it awaits it.
  - So an `async def` function works, and so does an object whose `__call__` is async.
- **One event loop for the whole `run_eval` call** (`asyncio.Runner`).
  - **Why:** a client you create once and reuse (for example an HTTP client) works on every case. A new loop per case would break it.
- **Inside a running event loop** (Jupyter, async code):
  - A **sync** agent works.
  - An **async** agent: `run_eval` raises a clear error before anything is saved: "run_eval can't run an async agent inside a running event loop (Jupyter); ...".

### 5.6 Report data keys (new)

`build_report()` works out these values, so the page only draws them.

| Key | What it is | When there is no value |
|---|---|---|
| `cell.stats` | A ready string for the cell, for example `2.0k tok · 1.5 turns · 3.5 s` | `""` |
| `result.tokens`, `result.turns`, `result.seconds` | The values of one run (for the case panel) | `None` |
| `setup.tokens_per_run` | A number for the "Tokens / run" card | `None` |
| `setup.avg_seconds` | A number for the "Avg time / case" card | `None` |

---

## 6. The database file

All runs go into **one SQLite file**, for example `evals.db`. New runs are added to the same file.

It has 2 tables.

### Table 1: `runs` (one row per run)

It says who ran and what the model saw.

| Column | Example | Required? |
|---|---|---|
| `run_id` | `20261202-101500-a1b2` | yes, made by the recorder |
| `created_at` | `2026-12-02T10:15:00Z` | yes, made by the recorder |
| `experiment` | `exp03-tool-choice` | yes |
| `model` | `claude-haiku-5-5` | yes |
| `harness` | `claude-agent-sdk` | yes |
| `label` | `vague tools` | yes |
| `system_prompt` | `You are a shop support assistant...` | no |
| `tools` | `[{"name": "get_order", "shown_name": "lookup", "description": "Gets information."}]` | yes (JSON text) |

- `name` is the tool's real name in your code.
- `shown_name` is the name the model saw. If you leave it out, it's the same as `name`.
  - **Why both names:** in Exp 03 the model sees `lookup`, but the code runs `get_order`. Without both names, the page would look wrong.

### Table 2: `cases` (one row per case, per run)

It says what happened in one case.

| Column | Example | Required? |
|---|---|---|
| `run_id` | `20261202-101500-a1b2` (links to `runs`) | yes |
| `case_id` | `c01` | yes |
| `input` | `Where is my order 1003?` | yes |
| `expected_tools` | `["get_order"]` | yes (JSON text) |
| `called` | `[{"tool": "get_order", "args": {"order_id": "1003"}}]` | yes (JSON text) |
| `verdict` | `PASS`, `FAIL` or `ERROR` | yes |
| `reason` | `same as expected` | yes |
| `answer` | `Your order 1003 has shipped.` | no |
| `cost_usd` | `0.0021` | no |
| `tokens` | `2040` | no |
| `turns` | `2` | no |
| `seconds` | `3.4` | no |

- Tool names in `expected_tools` and `called` are always **real** names.
- Lists are stored as JSON text. **Why:** 2 simple tables are enough; no extra table for tool calls.
- Every INSERT names its columns. **Why:** adding a column later can't shift values into the wrong column.

**An old `evals.db` (made before `tokens`, `turns`, `seconds`)**
- There is no migration.
- The library stops with a clear error: "old evals.db, delete it".
- Both parts check this:
  - the recorder, before it writes;
  - the page maker: `load_runs` checks the columns before it reads.
- **Why:** this is a small lab tool. Deleting the file and running again is cheaper than migration code.

---

## 7. Checks

**You call the recorder with a missing or wrong value** (for example, no `model`, or `passed="yes"` instead of `True`/`False`)
- **What happens:** the recorder raises an error at once, naming the value.
- **Why:** bad data never gets into the file.

**`tokens`, `turns` or `seconds` has a wrong value**
- `True` / `False` is rejected (in Python a bool is also a number).
- A negative number is rejected.
- `tokens` and `turns` must be whole numbers (ints). `seconds` can have decimals.
- **What happens:** the same as above: an error at once, naming the value, and nothing saved.

**The same case id has a different question in another run**
- **What happens:** the page shows a warning on that row.
- **Why:** someone edited the case, so the runs aren't a fair comparison.

**The file or experiment has no runs**
- **What happens:** the command stops with "no runs found for exp03-tool-choice".
- **Why:** an empty page would be confusing.

**`run_eval` gets a bad case or setting**
- All of these are checked **before any agent call**, and nothing is saved:
  - Each case has `case_id`, `input` and `expected_tools`.
  - `case_id` and `input` are text. `expected_tools` is a list of text.
  - Every `case_id` is unique.
  - `models` is a non-empty list of text.
  - `repeats` is a whole number, 1 or more.
- **What happens:** the run stops with a clear message that names the case or the setting.

The `run_eval` crash rules are in 5.4.

---

## 8. What the page shows

### 8.1 The grid

- **Rows:** cases. A row is experiment + case id, so 2 experiments that both have `c01` never mix.
- **Columns:** setups, for example "haiku · clear" and "haiku · vague". A column is experiment + model + label.
  - The experiment name shows in the column only when the page holds more than one experiment.
- **Column header:** the setup name and the harness.

What a cell says:

| Runs of that setup | Result | Cell shows |
|---|---|---|
| 1 run | passed | PASS |
| 1 run | failed | FAIL |
| several runs | all passed | STABLE |
| several runs | some passed | FLAKY |
| several runs | none passed | ALWAYS FAILS |

- An ERROR run is grey.
- An ERROR run is **left out** of the pass rate.
  - **Why:** a network error is not the model's fault.

Under the word, a cell shows **averages** of tokens, turns and time:
- Example: `2.0k tok · 1.5 turns · 3.5 s`.
- **Formats:**
  - Seconds: 1 decimal, `3.2 s`.
  - Turns: 1 decimal, `1.5 turns`.
  - Tokens: round the average to a whole number first. Under 1,000: `850 tok`. From 1,000 up: one decimal with `k`, `2.0k tok`. So 999.7 rounds to 1000 and shows `1.0k tok`.
- The cell shows only the parts that exist. Example: only seconds recorded → `3.5 s`. None recorded → no line.

**Rule for every average (cells and score cards):**
- It uses only the rows that recorded that value.
- ERROR rows are left out, the same as for the pass rate.

### 8.2 Score cards (one per setup)

- Passed / judged, for example "9 / 10".
- Cost per run. The total cost is in small text below it.
- **Tokens / run.** Worked out like cost per run: the sum of tokens ÷ the runs that recorded tokens.
- **Avg time / case.** The average seconds of the judged cases that recorded seconds.
- "not recorded" for any of these when the runs have no value for it.

**Why cost per run:** 5 runs of one model against 1 run of another would make the totals unfair.

### 8.3 Click a row: the case panel

- Click a row, and a panel opens **right under that row**. You don't need to scroll.
- Click the row again to close it.
- Opening one row closes any other open row.

The panel shows 4 things, in this order:

1. **Input:** the question the model got.
2. **Tools given:** each tool's name, shown name and description.
   - If every setup saw the same tools and system prompt, they appear once.
   - If not, each setup's version appears. In Exp 03, clear vs vague is the whole point.
3. **Expected tools.**
4. **A table of every setup × every run.** Each row has:
   - The tools called, with their args.
   - PASS / FAIL / ERROR, with the reason.
   - The cost.
   - The tokens, turns and seconds of that run (not averages).
   - A closed "show answer" link.

**Important:** the built-in check only looks at tool names. Nothing grades the answer text, unless you pass your own `check=`.

---

## 9. Exp 03: the first user

- Exp 03 is a **separate project**. It is only a user of the library, the same way a stranger would be.
- Nothing in this doc is a requirement for Exp 03's own code.
- **Plan:** after this build, Exp 03 moves to `run_eval`. That move is handled in its own session.

---

## 10. Tests

All tests use **fake agents**. No test makes a paid model call.

### 10.1 First version (done)

- [ ] **Recorder:** it saves a correct `runs` row and a correct `cases` row.
- [ ] **Setups:** the same model with 2 labels gives **2 columns**, not 2 repeats.
- [ ] **Cell words:** STABLE, FLAKY, ALWAYS FAILS, PASS and FAIL each show in the right case.
- [ ] **ERROR:** an ERROR run is left out of the pass rate.
- [ ] **Bad value:** the recorder raises an error that names the value.
- [ ] **Filter:** `--experiment` shows only that experiment's runs.
- [ ] **End to end:** a small test database gives an HTML page with the case ids and the setup names.

These have IDs T0–T16. The tests folder adds T17–T21.

- **This doc is the source of truth for test IDs.** `plan.md` is out of date: it lists only T0–T16.
- **Fix a duplicate ID:** T21 is used twice today.
  - `tests/test_cli.py` keeps **T21** (pyproject needs Python 3.11).
  - The one in `tests/test_recorder.py` becomes **T53**: called args that can't be saved as JSON → an error that names `called`, and nothing is saved. The test function must be renamed to `test_t53_...`.

### 10.2 Runner, tokens, turns, time (new)

Each line: what we do → what we expect.

- **Merged tests** are one test function with `pytest.param` cases. Each case keeps its own ID as the param id, so every spec line below still holds.
- **Folded tests** are one ID now; their lines are merged into one.
- **Every test uses a fake agent.**

**The `run_eval` loop**
- **T22** 2 models × 3 repeats × 4 cases → 6 `runs` rows and 24 `cases` rows. Each `runs` row has the right `label`, `harness`, `system_prompt` and `tools`.
- **T24** Cases and sync agents (parametrized):
  - **T24** Cases as a Python list → every case is saved, with `case_id`, `input` and `expected_tools`.
  - **T23** Cases from a `cases.json` path → the same rows as from the same list in Python.
  - **T25** A normal (sync) fake agent → every case is saved.
- **T26** An `async` fake agent → it runs through `asyncio`, and every case is saved.
- **T54** Progress lines → one line per case (4 cases print 4 lines). PASS prints `[claude-haiku-5-5 · run 1/3] c01 PASS 3.2 s`. FAIL adds ` — <reason>`. ERROR adds ` — <ExcType: msg>`. (T27 folded in.)
- **T55** The return value → `{"db": path, "models": {model: {"passed", "failed", "error"}}}` with the right counts. One line per model is printed at the end.
- **T56** A case uses `question` instead of `input` → the run stops before any agent call (the fake agent is never called). The message names the case and `input`. Nothing from that run is saved: no `runs` row, no `cases` rows.

**Crash rules**
- **T28** The agent raises on case c02 → c02 is ERROR with seconds and reason `"ExcType: message"`, and c03 still runs.
- **T29** Bad return value (parametrized). The run stops at once, the message names the case, and nothing from that run is saved (no `runs` row, no `cases` rows):
  - **T29** The agent returns a tuple, not an `AgentResult`.
  - **T30** The agent returns an `AgentResult` with a bad `calls` item (no `"tool"`).
- **T31** A custom check raises → the run stops at once, the message names the case, and nothing from that run is saved (no `runs` row, no `cases` rows).
- **T32** Every case of a run is ERROR → the warning "check my_agent" is printed.
- **T33** The agent raises `KeyboardInterrupt` on c02 → the run stops, the interrupt reaches the caller, c01 is kept, and no ERROR row is saved for c02.

**Cleaning the calls**
- **T34** Tool name `mcp__shop__get_order` → saved and checked as `get_order`.
- **T35** Args as JSON text `'{"order_id": "1003"}'` → saved as the dict `{"order_id": "1003"}`.
- **T36** Calls `[b, a, a]` with expected `[a, b]` → saved in that order with the duplicate kept, and the built-in check says PASS (order and duplicates ignored). (T41 folded in.)

**The built-in check** (parametrized)
- **T37** Built-in check reasons:
  - **T37** Called = expected → PASS, reason `same as expected`.
  - **T38** Expected `[]` and called `[]` → PASS, reason `same as expected`.
  - **T39** Expected `[get_order]`, called `[]` → FAIL, reason `missing [get_order], extra []`.
  - **T40** Expected `[get_order]`, called `[get_order, cancel_order]` → FAIL, reason `missing [], extra [cancel_order]`.
- **T42** `check=fn` that returns `(False, "wrong args")` → the case is FAIL with reason `wrong args`. `fn` gets the **cleaned** calls: prefix stripped, args parsed into a dict.

**Tokens, turns, time: saving**
- **T43** `run_eval` with an `AgentResult` that has tokens, turns, cost and an answer → the `cases` row has all of them, plus `seconds` from the runner's timer.
- **T44** `EvalLog.case(..., tokens=2040, turns=2, seconds=3.4)` → the row has those values; left out → NULL. `EvalLog.error(..., seconds=1.2)` → the ERROR row has `seconds` 1.2. (T45 folded in.)
- **T46** `tokens=True`, `turns=-1`, `seconds=-0.5`, `turns=1.5`, `tokens=10.5` → each raises an error that names the value, and nothing is saved.

**Tokens, turns, time: the page**
- **T47** Cell stats (parametrized), checked on `cell.stats`:
  - **T47** 2 runs (tokens 1500 and 2500, turns 1 and 2, seconds 3 and 4) → `2.0k tok · 1.5 turns · 3.5 s`.
  - **T57** Average tokens 850 → `850 tok`. 2,040 → `2.0k tok`. 999.7 → `1.0k tok`.
  - **T58** Only seconds → `3.5 s` alone. No values → `""`.
- **T48** The case panel data → each `result` has its own `tokens`, `turns` and `seconds`, not the average.
- **T49** A setup with tokens and seconds → `setup.tokens_per_run` and `setup.avg_seconds` have the right numbers (checked in the report data, not the page labels).
- **T50** A setup with no tokens and no seconds → `setup.tokens_per_run` and `setup.avg_seconds` are `None` (the page shows "not recorded").
- **T59** A cell with 1 PASS row (2,000 tokens, 3 s) and 1 ERROR row (10 s) → the averages ignore the ERROR row: `2.0k tok · 3.0 s`. Same for the score cards.
- **T60** "Tokens / run" with 3 runs, only 2 of them with tokens → sum ÷ 2.

**Async and validation**
- **T62** An async agent that saves the running loop on each case → every case saw the same event loop.
- **T63** An async agent, `run_eval` called inside a running loop → a clear error ("can't run an async agent inside a running event loop"), and nothing is saved.
- **T64** Bad input (parametrized) → the run stops before any agent call (the fake agent is never called), the message names the problem, and nothing is saved:
  - `case_id` not text, `input` not text, `expected_tools` not a list of text;
  - a duplicate `case_id`;
  - `models=[]`, or a model that is not text;
  - `repeats=0`.
- **T65** A call with args text `'{"order_id": "10'` (cut off) → that case is FAIL with reason `args not valid JSON: {"order_id": "10`, and the next case still runs.
- **T66** An object whose `__call__` is `async` → it is awaited, and every case is saved.

**Old database**
- **T51** An `evals.db` with the old `cases` table (no `tokens`, `turns`, `seconds`) → the recorder stops with "old evals.db, delete it", and nothing is written.
- **T61** The same old `evals.db` given to the command → `load_runs` stops with "old evals.db, delete it", and the command exits with 1, without a traceback.

**End to end**
- **T52** A tiny **async** fake agent, `run_eval` on 2 cases, then the command → the HTML page has the case ids, the setup name and the tokens text.

---

## 11. Not now (later, maybe)

- An AI judge, or grading of answer text (you can do it in your own `check=`).
- Hosting, a database server or a web server.
- Multi-agent runs, including a per-call `agent` field that says which agent made each call.
- A built-in tool-order check, args check or answer check. Use `check=` for these.
- A built-in price table, or `run_eval(prices=...)` (would need separate input/output token fields). For now, `my_agent` works out `cost_usd`.
- Framework helper functions inside the library. `examples/` shows how instead.
- Publishing to PyPI, after Exp 03 works with the library.
- Moving to its own open-source GitHub repo. This **will** happen, after Exp 03 works with it. The license and repo name get decided then.
- Company scale: a shared database server, history views over months, logins, full traces. That's covered by the future "real eval tool" experiment instead.

---

## 12. Folder layout

```
agent-eval-dashboard/
├── pyproject.toml            # adds the "agent-eval-dashboard" command; Python >=3.11
├── README.md                 # the 4 steps from section 4, both ways in
├── specs/
│   └── design.md             # this file
├── src/agent_eval_dashboard/
│   ├── __init__.py           # exports run_eval, AgentResult, EvalLog
│   ├── recorder.py           # Part 1
│   ├── runner.py             # Part 2: run_eval, AgentResult, cleaning, _builtin_check (private)
│   ├── report.py             # Part 3: read, check, group
│   ├── cli.py                # Part 3: the command
│   └── template.html         # Part 4
├── examples/                 # ready my_agent files; never imported by the library
│   ├── own_loop_anthropic.py     # plain Anthropic API loop
│   ├── claude_agent_sdk.py
│   ├── langgraph_create_agent.py # langchain create_agent
│   └── openai_agents_sdk.py
└── tests/
```

**The examples:**
- Each one fills `calls`, `answer`, `tokens`, `turns` **and `cost_usd`**.
  - Claude Agent SDK: `cost_usd` comes from `total_cost_usd`.
  - The other 3: `cost_usd` is worked out from input and output tokens with the developer's own prices (2 lines, with a comment that points to the provider's price page).
- They add no dependencies to the library. You install the framework yourself to run one.
- Drafts exist. Only the Claude Agent SDK one has run for real so far.
- **Each example must be run once for real before release.**

---

## 13. Done means

- Every test in section 10 passes, with fake agents only.
- The library still uses only the standard library and needs Python 3.11 or newer.
- The test in `tests/test_recorder.py` that is now T53 has been renamed.
- **The README is rewritten:** the 4 steps around `run_eval`, the `EvalLog` way, the token recipes and the `mcp__` note. It uses `case_id` and `input`, not `id` and `question`.
- **The draft examples are updated:** each takes `my_agent(input, model)` and returns an `AgentResult`, not a tuple. They then move into `examples/`.
- **Every example and the README's `my_agent` fill both `tokens` and `cost_usd`:** `total_cost_usd` for the Claude Agent SDK, and the 2-line token × price formula for the others.
- **One real smoke run:** `run_eval` with one cheap model on a few cases, then the command, then open the page and see the cells, score cards and panel.
- Each file in `examples/` has been run once for real.
