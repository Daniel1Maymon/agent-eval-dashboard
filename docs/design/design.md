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
- **Batch:** all the runs from one `run_eval` call (every model × every repeat). One batch = one entry in the run list on the page.
  - Example: `run_eval(models=[haiku, sonnet], repeats=3)` → 6 runs, 1 batch.
- **Run history:** the list of every batch in the file, newest first.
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
- Show that file as a page with run history: a local server on your own computer, or one offline HTML file.

**It does NOT:**
- Know your agent or your framework. You write `my_agent`, a small wrapper around your own agent.
- Ship helper functions for each framework. The `examples/` folder shows how instead.
- Grade the answer text. If you want that, pass your own `check=`.
- Care which harness you use.
- Show per-agent detail for multi-agent workflows (yet). A multi-agent workflow is logged as **one run**: one input, one PASS/FAIL, and all tool calls in one list.

**Why:** the library stays small, and anyone can use it with any agent.

**Scale: a learning tool, not a production product.**
- It's made for a small lab: tens of cases, a few models, a few repeats.
- It is NOT made for company scale: thousands of cases, shared storage, a hosted server, logins.
  - The run list (section 8.4) is a simple list of your own batches in one local file. It is not a history tool with search, charts or deletes.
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
- All the runs of one call share one new batch id. So one call = one batch = one entry in the run list.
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
[claude-haiku-5-5 · run 1/3] c02 FAIL 2.8 s — Missing tools: [get_order]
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

### Step 3: Start the page

```
agent-eval-dashboard evals.db
```

- It starts a small server on your own computer and opens your browser.
- It prints one line: `Serving at http://localhost:8000  (Ctrl+C to stop)`.
- Refresh the browser to see new runs. You can leave it running while `run_eval` works.
- Ctrl+C stops it. It prints `stopped`, with no traceback.
- `--experiment exp03-tool-choice` shows only that experiment's batches. Leave it out to show every batch in the file.
- `--no-browser` starts the server but does not open a browser (for tests and CI).

### Step 4: Or write one offline file

```
agent-eval-dashboard evals.db --experiment exp03-tool-choice -o report.html
```

- It writes the same page, with all the batches inside, as one file. No server is needed: double-click `report.html`. It needs no internet.
- `--experiment` still filters. `--no-browser` is ignored with `-o`.
- `-o` has **no default** any more (today it defaults to `report.html`). Without `-o`, the command starts the server. Every current test already passes `-o`.
- Use it to send the results to someone, or to keep a copy.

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
- **`batch=` (optional).** Each `EvalLog` is its own batch by default. To show several `EvalLog` runs as one entry in the run list, give them the same text:

  ```python
  batch = "my-batch-1"
  for model in MODELS:
      log = EvalLog(db="evals.db", ..., model=model, batch=batch)
  ```

### What the README must say

- **The 4 short steps**, now built around `run_eval`. Step 3 is the local server; Step 4 is the offline `-o` file.
- **`EvalLog(batch=...)`** in the `EvalLog` section: without it each `EvalLog` is its own batch; with the same text, runs share one entry in the run list. (A note for the README rewrite. The README is not edited in this step.)
- **Batches and FLAKY:** a cell compares runs only inside one batch. `run_eval(repeats=1)` called 3 times gives 3 batches of 1 run each, so a cell never says FLAKY. Use `repeats=3` in one call to check stability.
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

- **Files:** `report.py`, `cli.py` and `server.py`
- **Job:** it reads the runs from the SQLite file, groups them into batches and each batch by setup, and makes the HTML page.
  - `cli.py` with `-o`: writes the page to a file.
  - `cli.py` without `-o`: calls `server.py`, which serves the same page at `http://localhost:<port>`.
- **Why:** these are the commands from Steps 3 and 4.

### Part 4: The page

- **File:** `template.html`
- **Job:** the page you see. The page maker puts the data inside it.
- **Rule:** plain HTML, CSS and JavaScript. No framework, no build step.

**Rule: the folder stands on its own.**
- `agent-eval-dashboard/` never imports anything from the lab repo, and has no lab-specific names or paths.
- **Why:** it will move to its own open-source GitHub repo. The move should be a plain folder copy.

**One more rule for all parts:** use only the Python standard library (`sqlite3`, `asyncio`, `inspect`, `json`, `http.server` and `webbrowser` are part of it). It needs Python 3.11 or newer.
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
                                     load_runs()     → rows (all, or one experiment)
                                     build_page()    → batches, newest first;
                                                       each batch calls
                                     build_report()  → setups, cell words,
                                                       pass rate, cost, tokens,
                                                       time, warnings
                                      │ one Python dict ("page data")
                                      ▼
                                  5. template.html   only draws, no logic
                                      │
                         ┌────────────┴─────────────┐
                         ▼                          ▼
              with -o: report.html        without -o: server.py
              (one file, data inside)     GET / → the same page, made again
                                          on every refresh

  cli.py = the command that runs 4 + 5, then writes the file or starts the server.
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
4. **Standard library only, and the page is always one self-contained HTML document.**
   - The server sends the exact page that `-o` writes. There is no JSON API and no second page.
   - **Why:** nothing extra to install. One page means one thing to test, and the offline file and the server never differ.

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
  - PASS, expected tools not empty: `All expected tools called`.
  - PASS, expected `[]` and nothing called: `No tool needed, none called`.
  - FAIL: `Missing tools: [get_order]` and/or `Extra tools: [cancel_order]`, one label per line (joined with `\n`; a label with nothing in it is left out). Tools are sorted, several joined with `, `. Example: `Missing tools: [get_order]\nExtra tools: [cancel_order]`.
  - The saved reason keeps the `\n`. The progress line prints it on one line, with ` · ` in place of each `\n` (the same for a reason from your own check). The page shows the line breaks.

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

**Page data (new, for run history).** `build_page(runs, title, now)` wraps one `build_report()` per batch. `render_html()` puts this dict in the page. The page only draws it.

| Key | What it is |
|---|---|
| `title` | The experiment name, or `All experiments` |
| `show_experiment` | `True` only when the batches hold more than one experiment (then the list shows experiment headings) |
| `batches` | A list, **newest first** |
| `batch.id` | The batch id (`runs.batch_id`, or `legacy-<first run_id>` for old rows; see 6.1) |
| `batch.experiment` | The experiment of the batch |
| `batch.when` | Ready text of the first run's `created_at`, in the local time of the computer that runs the command, for example `Dec 2, 17:12` |
| `batch.label` | The label (several labels are joined with ` / `) |
| `batch.models` | A list of `{"name", "passed", "judged"}`, one per setup, in the order of `report.setups` |
| `batch.repeats` | The most runs of any one setup in the batch |
| `batch.cases` | The number of distinct case ids in the batch |
| `batch.last_saved` | Ready text, for example `last case saved 12 s ago` (see 8.4) |
| `batch.report` | The `build_report()` dict for **this batch's runs only** |

- `build_report()` itself does not change. It just gets the runs of one batch.
- `now` is a parameter so the "ago" text can be tested with a fixed time.
- **Newest first** = by the rowid of the batch's first run, highest first.
- `render_html()` does not change: it puts any dict into the template and escapes every `<`.
  - T14 and T17 switch from `render_html(build_report(...))` to `render_html(build_page(...))`, so they test the real page data.

### 5.7 The local server (`server.py`)

- **What it serves:** on every `GET /`, it reads the file again, calls `build_page` and `render_html`, and sends that page. This is why a refresh shows new runs.
  - The selected batch lives in the URL hash, `#batch=<id>`. The hash never reaches the server.
  - The query string is ignored: `/?x=1` is the same as `/`.
- **Built on:** `http.server.ThreadingHTTPServer` with its own `BaseHTTPRequestHandler`. Never `SimpleHTTPRequestHandler`.
  - **Why:** `SimpleHTTPRequestHandler` serves files from the folder. We serve exactly one page and nothing else.
- **Routes, checked in this order:**
  1. The `Host` header must be `127.0.0.1:<port>` or `localhost:<port>` (the real port). Anything else, or no `Host` → **403**.
     - **Why:** a bad web page could point its own domain name at 127.0.0.1 ("DNS rebinding") and read your results. Checking `Host` stops it.
  2. `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD` and `OPTIONS` → **405**.
  3. A path other than `/` (for example `/favicon.ico` or `/evals.db`) → **404**.
  4. `GET /` → **200** with the page, `Content-Type: text/html; charset=utf-8`.
- **Reading the file:** one read-only connection per request (`mode=ro`, as `load_runs` does today). The viewer never writes the file: its bytes and its modified time stay the same.
- **Address:** it binds to `127.0.0.1` only, never `0.0.0.0`.
  - Port 8000 is the default. If port 8000 is busy, it binds to a free port (port 0) instead, and prints the real URL.
  - The server function takes a `port` argument (default 8000). Tests pass 0. It is not a command-line flag.
- **Start order:** load the runs once → bind the port → open the browser (unless `--no-browser`) → print `Serving at http://localhost:<port>  (Ctrl+C to stop)` (flushed at once) → serve.
  - No runs, or an old file, at start → the same message as today, exit 1, before binding.
- **While it runs:**
  - The per-request log lines are turned off, so the terminal shows only the 2 lines this doc names.
  - A read that fails during a `GET` (for example the file was deleted) → **500** with the error as plain text. The server keeps running.
- **Ctrl+C:** it closes the server, prints `stopped`, and exits with 0. No traceback.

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
| `batch_id` | `20261202-171230-91e186` | no (new). Old rows have NULL. |

- `batch_id`: `run_eval` makes one new id per call and gives it to every (model, repeat) run of that call.
- `EvalLog(batch=...)` saves the given text. Without `batch=`, `EvalLog` saves a new id of its own (never NULL).
  - **Why never NULL:** NULL means "an old row" (see 6.1). Two `EvalLog` runs in a row with the same label would otherwise be joined into one batch.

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
| `reason` | `All expected tools called` | yes |
| `answer` | `Your order 1003 has shipped.` | no |
| `cost_usd` | `0.0021` | no |
| `tokens` | `2040` | no |
| `turns` | `2` | no |
| `seconds` | `3.4` | no |
| `saved_at` | `2026-12-02T17:20:58Z` | no (new). Written by `EvalLog.case()` and `EvalLog.error()`, in UTC. Old rows have NULL. |

- `saved_at` is used only for the "last case saved … ago" text (see 8.4). For an old row it falls back to the run's `created_at`. That is the run's start time, so an old batch looks a little older than it is.
- Tool names in `expected_tools` and `called` are always **real** names.
- Lists are stored as JSON text. **Why:** 2 simple tables are enough; no extra table for tool calls.
- Every INSERT names its columns. **Why:** adding a column later can't shift values into the wrong column.

### 6.1 Older files

There are 2 kinds of older file.

**A very old `evals.db` (made before `tokens`, `turns`, `seconds`)**
- There is no migration.
- The library stops with a clear error: "old evals.db, delete it".
- Both parts check this:
  - the recorder, before it writes (and before it adds any column);
  - the page maker: `load_runs` checks the columns before it reads (with `-o` and with the server).
- **Why:** this is a small lab tool. Deleting the file and running again is cheaper than migration code.

**A file made before `batch_id` and `saved_at` (it has `tokens`, `turns`, `seconds`)**
- This file is still supported.
- **The recorder adds the columns.** When an `EvalLog` opens the file (it writes anyway), it adds a missing `runs.batch_id` or `cases.saved_at` with `ALTER TABLE ... ADD COLUMN`. Every old row stays, with NULL in the new column.
- **The page maker never adds them.** It opens the file read-only. A missing column is read as NULL for every row.
  - **Why:** the viewer must never change your file.
- **Old rows (NULL `batch_id`) are grouped like this:**
  - Take all runs in rowid order, **before** the `--experiment` filter.
  - Runs that sit next to each other, all with NULL `batch_id` and the same experiment + label + harness, form one batch.
  - Anything else in between (a different label, harness or experiment, or a run with a `batch_id`) ends the batch.
  - The batch id is `legacy-<run_id of its first run>`.
  - **Why before the filter:** otherwise 2 runs of experiment A with a run of experiment B between them would look like neighbours and be joined.
- **Why this rule:** old `run_eval` calls wrote their runs one after another with the same label. So one old call becomes one batch.
- **Known limit (old files only):** an old file can't tell apart 2 calls that ran back to back with the same experiment, label and harness. They become one batch, so 3 old `repeats=1` calls can show FLAKY. Files written after this change always split by `batch_id`.

---

## 7. Checks

**You call the recorder with a missing or wrong value** (for example, no `model`, `passed="yes"` instead of `True`/`False`, or `batch=""` / `batch=5` instead of non-empty text)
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

The page has 2 sides (see 8.4):
- **Left:** the run list. One entry per batch, newest first.
- **Right:** the dashboard of the selected batch: score cards (8.2), the grid (8.1) and the case panel (8.3).

**Everything on the right comes from the selected batch only.** Cards, cells and panels never mix runs from 2 batches.

### 8.1 The grid

- **Rows:** cases. A row is experiment + case id, so 2 experiments that both have `c01` never mix.
- **Columns:** setups, for example "haiku · clear" and "haiku · vague". A column is experiment + model + label.
  - The experiment name shows in the column only when the batch holds more than one experiment. That happens only when `EvalLog(batch=...)` is shared across experiments.
- **Column header:** the setup name and the harness.

What a cell says:

| Runs of that setup (in this batch) | Result | Cell shows |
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

### 8.2 Score cards (one per setup in the batch)

- Passed / judged, for example "9 / 10".
- Cost per run. The total cost is in small text below it.
- **Tokens / run.** Worked out like cost per run: the sum of tokens ÷ the runs that recorded tokens.
- **Avg time / case.** The average seconds of the judged cases that recorded seconds.
- "not recorded" for any of these when the runs have no value for it.

**Why cost per run:** 5 runs of one model against 1 run of another would make the totals unfair.

### 8.3 Click a cell: the case panel

- **Each cell is its own button.** The cell is the colored box (STABLE, FLAKY, ALWAYS FAILS, PASS, FAIL, ERROR).
  - It is a real `<button>`, so Enter and Space work.
  - It carries the row and the column, for example `data-case="3" data-col="1"`. The column links it to that setup's runs in `report.cases[3].cells[1].results`.
- Click a cell, and a panel opens **right under that row**. You don't need to scroll.
- The panel shows **only that column's runs** (that model + label) for that case.
- Click another cell in the same row → the panel switches to that column.
- Click the same cell again → the panel closes.
- Each row has its own panel. Opening a panel in another row keeps the open ones open, so nothing above the clicked cell moves. Close ✕ closes only that row's panel; Escape closes the panel of the row that has focus (else the last one opened).
- Choosing another run in the left list closes all panels. The open panels are not stored in the URL hash.
- Clicking the case text (the first column) does nothing.
- The case text in the first column shows at most 2 lines, cut with `…`. Hover it to see the full input. The case id line and the warning are never cut.
- The legend says `Click a cell to see its runs.` (it used to say "Click a row").

The panel shows, in this order:

1. **Header:** `<model> · <label>` (the setup name).
2. **Input:** the question the model got, on its own line.
   - A long input shows at most 4 lines, cut with `…`. A "show full input" link appears under it only when the text is really cut; it opens the rest and becomes "show less". Line breaks in the input are kept. The link closes again when the panel redraws.
3. **Expected tools**, on the line below the input.
4. **One block per run** of that setup. Each block has:
   - **A top line:** `Run n`, PASS / FAIL / ERROR, the cost, the tokens, turns and seconds of that run (not averages), and a closed "show answer" link on the right.
   - **Below it, the reason** (PASS, FAIL and ERROR alike), indented under the verdict, in the same column as the calls. Its line breaks are shown, so `Missing tools:` and `Extra tools:` sit on two lines.
   - **Below the reason, one line per tool call**, numbered `1.`, `2.`, with its args, indented under the verdict. A run with no calls shows `no tool called`. A call to one of the expected tools has its tool name in green bold.
   - On a narrow screen (under 1000px) the top line keeps `Run n` and the verdict; the reason comes next, then the numbers and the "show answer" link each on their own line, then the calls.
   - Text args longer than 60 characters are cut, with a `…` that opens the rest.
5. **A closed "show tools & prompt" link.** Open it to see that setup's system prompt and each tool's name, shown name and description.
   - **Why closed:** it is the same text on every panel. In Exp 03 it still matters (clear vs vague), so it is one click away.

**Important:** the built-in check only looks at tool names. Nothing grades the answer text, unless you pass your own `check=`.

### 8.4 The run list (left side)

```
┌───────────────────────────┬──────────────────────────────────────────────┐
│ RUNS · NEWEST FIRST       │ Dec 2, 17:12 · clear tools                   │
│ ┌───────────────────────┐ │ 3 models · 3 repeats · 15 cases              │
│ │ Dec 2, 17:12          │ │ last case saved 4 min ago                    │
│ │ clear tools           │ │                                              │
│ │ haiku 40/45 · sonnet  │ │ [card haiku] [card sonnet] [card opus]       │
│ │ 45/45 · opus 45/45    │ │                                              │
│ └───────────────────────┘ │ Case            haiku    sonnet   opus       │
│   Dec 2, 15:10            │ c01 Where is…   STABLE   STABLE   STABLE     │
│   clear tools             │ m01 Cancel…     ALWAYS…  STABLE   STABLE     │
│   haiku 10/10             │ ...                                          │
└───────────────────────────┴──────────────────────────────────────────────┘
```

**One entry = one batch** (one `run_eval` call, or `EvalLog` runs with the same `batch=`). It shows:
- the date and time (`batch.when`);
- the label;
- one score per setup, for example `haiku 40/45 · sonnet 45/45 · opus 45/45`.

**Rules:**
- Newest first. The newest batch is selected when the page opens.
- Click an entry → the right side shows that batch's dashboard.
- The selected batch is kept in the URL hash, `#batch=<id>`. So a refresh keeps the same batch.
  - An unknown id (for example a deleted batch) → the newest batch.
- **Experiment headings** in the list show only when the page holds more than one experiment (`show_experiment`).
- The right side has a head: the date and time, the label, the number of models, repeats and cases, and the "last case saved" text.

**"last case saved … ago"**
- Every batch shows it. It is worked out in Python from the newest `saved_at` of the batch (or `created_at` for old rows) and `now`.
- Formats (whole numbers, rounded down):
  - under 60 seconds: `last case saved 12 s ago`;
  - under 60 minutes: `last case saved 4 min ago`;
  - under 24 hours: `last case saved 3 h ago`;
  - 24 hours or more: `last case saved 2 d ago`.
- There is no "running" label. **Why:** the library can't know if a run is still going (it may have crashed). The "ago" text lets you judge.
- A batch that is still running shows the cases saved so far. Refresh to see more.
- In an `-o` file, `now` is the time the file was written. The text does not change later.

**A batch never mixes with another batch.**
- A consequence: `run_eval(repeats=1)` called 3 times = 3 batches of 1 run each. Each cell says PASS or FAIL, **never FLAKY**.
- To check stability, use `repeats=3` in one call.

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
- **T54b** A two-line built-in reason → saved as `Missing tools: [get_order]\nExtra tools: [cancel_order]`, printed on one line as `— Missing tools: [get_order] · Extra tools: [cancel_order]`.
- **T54c** A custom check's reason `a\nb` → saved as is, printed on one line as `— a · b`.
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
  - **T37** Called = expected → PASS, reason `All expected tools called`.
  - **T38** Expected `[]` and called `[]` → PASS, reason `No tool needed, none called`.
  - **T39** Expected `[get_order]`, called `[]` → FAIL, reason `Missing tools: [get_order]`.
  - **T40** Expected `[get_order]`, called `[get_order, cancel_order]` → FAIL, reason `Extra tools: [cancel_order]`.
  - **T40b** Expected `[]`, called `[x]` → FAIL, reason `Extra tools: [x]`.
  - **T40c** Both missing and extra tools → FAIL, two-line reason `Missing tools: [a_tool, get_order]\nExtra tools: [b_tool, cancel_order]`.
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
- **T51** An `evals.db` with the old `cases` table (no `tokens`, `turns`, `seconds`) → the recorder stops with "old evals.db, delete it", and nothing is written (no row, and no `batch_id` / `saved_at` column added).
- **T61** The same old `evals.db` given to the command, with `-o` and without `-o` (parametrized) → `load_runs` stops with "old evals.db, delete it", and the command exits with 1, without a traceback. Without `-o`, no port is bound and no browser opens.

**End to end**
- **T52** A tiny **async** fake agent, `run_eval` on 2 cases, then the command with `-o` → the HTML page has the case ids, the setup name and the tokens text.

### 10.3 Run history and the local server (new)

Each line: what we do → what we expect. Every test function name starts with its ID, for example `test_t67_run_eval_one_batch_id`.

- Server tests start the server in a thread with `port=0` and `--no-browser` (or `webbrowser.open` patched), and send requests with `http.client`.
- No test opens a real browser.

**Batches: saving**
- **T67** `run_eval` with 2 models × 2 repeats → all 4 `runs` rows have the same `batch_id`, and it is not NULL.
- **T68** `run_eval` called twice with the same label → 2 different `batch_id`s, and `build_page` gives 2 batches.
- **T69** 2 `EvalLog` runs in a row, same experiment + label + harness, no `batch=` → 2 different non-NULL `batch_id`s, and `build_page` gives 2 batches.
- **T70** 2 `EvalLog` runs with `batch="b1"` → both rows have `batch_id` `b1`, and `build_page` gives 1 batch.
- **T71** `EvalLog(batch="")` and `EvalLog(batch=5)` (parametrized) → an error that names `batch`, and nothing is saved.
- **T72** `EvalLog.case()` and `EvalLog.error()` → each `cases` row has `saved_at` in the form `YYYY-MM-DDTHH:MM:SSZ`.
- **T73** An older-but-supported file (has `tokens`, `turns`, `seconds`; no `batch_id`, no `saved_at`) with 2 runs, then a new `EvalLog` → both columns exist, every old row is still there with NULL in the new columns, and the new run is saved with a `batch_id`.

**Batches: reading**
- **T74** The same older-but-supported file given to `load_runs` + `build_page` (no `EvalLog`) → no error, 1 batch, and the file still has no `batch_id` column (the reader added nothing).
- **T75** 3 old runs in a row (NULL `batch_id`), same experiment + label + harness → 1 batch with 3 runs, id `legacy-<run_id of the first run>`.
- **T76** 3 old runs with labels A, B, A (NULL `batch_id`) → 3 batches. The label in between splits them.
- **T77** 3 old runs of experiments A, B, A (NULL `batch_id`, same label and harness), with `--experiment A` → 2 batches for A, not 1 (grouping happens before the filter).
- **T78** 3 batches saved one after another → `build_page(...)["batches"]` is newest first: the last saved batch is `batches[0]`.
- **T79** The same setup in 2 batches of 1 run each, c01 PASS in the first and FAIL in the second → batch 1's cell says PASS, batch 2's cell says FAIL, never FLAKY. Each batch's score card counts only its own runs (1 / 1 and 0 / 1).
- **T80** `show_experiment` → `False` when every batch has one experiment, `True` when the batches hold 2 experiments.
- **T81** `last_saved` with a fixed `now` (parametrized): newest `saved_at` 12 s before → `last case saved 12 s ago`; 4 min 30 s → `4 min ago`; 3 h → `3 h ago`; 50 h → `2 d ago`; old rows with NULL `saved_at` → worked out from the run's `created_at`.
- **T82** One batch of 3 models × 3 repeats × 15 cases, label `clear tools` → `batch.label` is `clear tools`, `batch.models` has 3 items with the right `passed` / `judged`, `batch.repeats` is 3, `batch.cases` is 15, and `batch.when` is the first run's `created_at` as local time. The test sets the time zone to UTC (`monkeypatch.setenv("TZ", "UTC")` + `time.tzset()`), so `2026-12-02T17:12:30Z` → `Dec 2, 17:12`.

**The page**
- **T83** 2 batches, command with `-o` → the file's embedded data holds both batch ids and both batches' case data. With `--experiment` → only that experiment's batches.
- **T84** Unknown `#batch=` falls back to the newest batch. Tested in 2 parts, without a browser:
  - Python: `batches[0]` in the embedded data is the newest batch, and every batch id is in the data.
  - A string check on `template.html`: it reads `location.hash`, and when no batch matches it picks `batches[0]`.
  - The real click and hash behavior is a manual check (see section 13).
- **T85** String checks on `template.html`: each cell is drawn as a `<button>` with `data-case` and `data-col`; the case row `<tr>` has no `role="button"` and no `tabindex`; the click handler looks up `[data-col]`, not `tr.fq`; and the text `Click a row` is gone (the legend says `Click a cell to see its runs.`).
- **T86** A case with 2 setups that have different results (setup 1: PASS, PASS; setup 2: FAIL) → `cells[0].results` holds only setup 1's 2 runs and `cells[1].results` holds only setup 2's 1 run. This is the data the panel draws.

**The local server**
- **T87** `GET /` → 200, `Content-Type: text/html; charset=utf-8`, and the body is the same page `render_html(build_page(...))` makes (same batch ids in the data). The server address is `127.0.0.1`.
- **T88** `GET /favicon.ico` and `GET /evals.db` (parametrized) → 404.
- **T89** `POST /`, `PUT /`, `PATCH /`, `DELETE /`, `HEAD /`, `OPTIONS /` (parametrized) → 405.
- **T90** `Host: evil.example:<port>` → 403. No `Host` → 403. `Host: localhost:<port>` and `Host: 127.0.0.1:<port>` → 200.
- **T91** Port busy: the test holds a **listening** socket on `127.0.0.1:<free port>`, then starts the server with that port → the server binds another port, prints `Serving at http://localhost:<real port>  (Ctrl+C to stop)`, and `GET /` on the real port gives 200.
- **T92** `--no-browser` → `webbrowser.open` (patched) is never called. Without it → called once, with the printed URL, after the port is bound.
- **T93** Viewing never writes: the file's SHA-256 and modified time before; 3 `GET /`; after → both the same.
- **T94** Refresh shows new runs: `GET /` → 1 batch; then `run_eval` adds a batch; `GET /` again → 2 batches, and the new one is first.
- **T95** The file is deleted while the server runs → `GET /` gives 500 with plain text; a second `GET /` is still answered (the server did not stop).
- **T96** The command without `-o` in a subprocess with `--no-browser`; wait for the `Serving at` line; send SIGINT → stdout ends with `stopped`, stderr has no `Traceback`, and the exit code is 0.
- **T97** The command without `-o` on a file with no runs → exits 1 with "no runs found", and no port is bound.
- **T98** A `GET /favicon.ico` (404) and a `GET /` → nothing is printed to stdout or stderr (the request log is off).

---

## 11. Not now (later, maybe)

- An AI judge, or grading of answer text (you can do it in your own `check=`).
- Hosting, a database server, or a server that other computers can reach. (The local server in 5.7 listens on your own computer only.)
- **Compare 2 runs** (▲ / ▼ in each cell and card, against a run you pick). **This is the first next step** after run history.
- Delete runs from the page.
- Search in the run list.
- Charts over time (for example the pass rate of one setup across batches).
- Multi-agent runs, including a per-call `agent` field that says which agent made each call.
- A built-in tool-order check, args check or answer check. Use `check=` for these.
- A built-in price table, or `run_eval(prices=...)` (would need separate input/output token fields). For now, `my_agent` works out `cost_usd`.
- Framework helper functions inside the library. `examples/` shows how instead.
- Publishing to PyPI, after Exp 03 works with the library.
- Moving to its own open-source GitHub repo. This **will** happen, after Exp 03 works with it. The license and repo name get decided then.
- Company scale: a shared database server, history views across teams and months, logins, full traces. That's covered by the future "real eval tool" experiment instead.

---

## 12. Folder layout

```
agent-eval-dashboard/
├── pyproject.toml            # adds the "agent-eval-dashboard" command; Python >=3.11
├── README.md                 # the 4 steps from section 4, both ways in
├── docs/design/
│   └── design.md             # this file
├── src/agent_eval_dashboard/
│   ├── __init__.py           # exports run_eval, AgentResult, EvalLog
│   ├── recorder.py           # Part 1
│   ├── runner.py             # Part 2: run_eval, AgentResult, cleaning, _builtin_check (private)
│   ├── report.py             # Part 3: read, check, group into batches and setups
│   ├── cli.py                # Part 3: the command (-o file, or the server)
│   ├── server.py             # Part 3: the local server (5.7)
│   └── template.html         # Part 4: run list + dashboard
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
- **Run history works on a real file:**
  1. Copy `experiment-03-tool-choice/evals-3models.db` to a scratch folder. Never use the original.
  2. Write down the copy's SHA-256.
  3. Run `agent-eval-dashboard <copy>`. The browser opens at the printed URL.
  4. The run list shows **1 batch** (an old file, so it is grouped by the rule in 6.1).
  5. Its scores are **haiku 40/45, sonnet 45/45, opus 45/45**, in the list and on the cards.
  6. Click a cell (for example haiku on m01). The panel opens under the row with only haiku's 3 runs. Click the same cell → it closes. Click sonnet's cell → it switches.
  7. Open "show tools & prompt" in the panel. The tools and prompt show.
  8. Put `#batch=nope` in the URL and refresh. The newest batch shows.
  9. Press Ctrl+C. It prints `stopped`, with no traceback.
  10. The copy's SHA-256 is the same as in step 2.
- **Manual checks of the page's clicks** (pure JavaScript, no test): a cell opens, switches and closes its panel; Enter and Space on a focused cell do the same; clicking a run in the list changes the right side and the URL hash.
