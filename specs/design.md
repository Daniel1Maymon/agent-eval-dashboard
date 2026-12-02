# agent-eval-dashboard: Design

> Date: 2026-12-02 · Status: draft, waiting for review
> Read time: about 10 minutes. Each section stands on its own.

---

## 1. The idea in 3 lines

- You test an AI agent on some cases, for example "Where is my order 1003?".
- This library turns your test results into **one web page** that compares models.
- You add **a few lines** to your test code, then run **one command**.

---

## 2. Words used in this doc

- **Case:** one test question, plus the tools we expect the agent to use.
  - Example: "Where is my order 1003?" → expect `get_order`.
- **Run:** one pass over all the cases, with one model.
- **Setup:** a model + a label.
  - Example: "haiku · clear tools" and "haiku · vague tools" are 2 setups.
- **Repeat:** running the same setup again, to check that it's stable.
- **Harness:** the code that runs the agent.
  - Examples: Claude Agent SDK, LangGraph, a plain API loop.
- **SQLite:** a database that lives in one normal file, for example `evals.db`. Python has it built in, so there's nothing to install.

---

## 3. What the library does and does NOT do

**It does:**
- Save your results in one SQLite file.
- Turn that file into one HTML page.

**It does NOT:**
- Run your agent. You do that.
- Decide PASS or FAIL. You do that.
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

For now we install it from the folder in this repo. It isn't on PyPI yet.

### Step 2: Add the recorder to your test loop

The 3 marked parts are new. Everything else is your own code.

```python
from agent_eval_dashboard import EvalLog

# NEW 1: start a record for this run
log = EvalLog(
    db="evals.db",                  # one file for all runs
    experiment="exp03-tool-choice",
    model="claude-haiku-5-5",
    harness="claude-agent-sdk",
    label="clear tools",
    system_prompt=SYSTEM_PROMPT,     # optional
    tools=[{"name": "get_order", "description": "Look up one order..."}],
)

for case in cases:
    try:
        calls, answer, cost = run_my_agent(case.question)          # your code
        passed = {c["tool"] for c in calls} == set(case.expected_tools)  # your check

        # NEW 2: save the result of one case
        log.case(
            case.id, case.question, case.expected_tools, calls,
            passed=passed, reason="same as expected",
            answer=answer, cost_usd=cost,
        )
    except Exception as e:
        # NEW 2b: the case crashed, so save it as an error
        log.error(case.id, case.question, case.expected_tools, reason=f"{type(e).__name__}: {e}")

# NEW 3: finish the run
log.close()
```

### Step 3: Build the page

```
agent-eval-dashboard evals.db --experiment exp03-tool-choice -o report.html
```

### Step 4: Open the page

Double-click `report.html`. It needs no server and no internet.

`--experiment` picks which runs to show. Leave it out to show every run in the file.

---

## 5. What we build: 3 parts

### Part 1: The recorder

- **File:** `recorder.py`
- **Job:** the `EvalLog` class from Step 2. It saves each run and each case into the SQLite file.
- **Why:** developers never touch the database themselves.

### Part 2: The page maker

- **Files:** `report.py` and `cli.py`
- **Job:** it reads the runs from the SQLite file, groups them by setup, and writes the HTML page.
- **Why:** this is the command from Step 3.

### Part 3: The page

- **File:** `template.html`
- **Job:** the page you see. The page maker puts the data inside it.
- **Rule:** plain HTML, CSS and JavaScript. No framework, no build step.

**Rule: the folder stands on its own.**
- `agent-eval-dashboard/` never imports anything from the lab repo, and has no lab-specific names or paths.
- **Why:** it will move to its own open-source GitHub repo. The move should be a plain folder copy.

**One more rule for all 3 parts:** use only the Python standard library (`sqlite3` is part of it).
**Why:** `pip install` adds nothing else to the developer's project.

---

### How the parts connect (architecture)

Data moves in one direction:

```
 YOUR test code                    THE LIBRARY
 ──────────────                    ─────────────────────────────────────────────
 runs the agent    ──calls──▶  1. recorder.py  (EvalLog)
 decides PASS/FAIL                    │ writes rows
                                      ▼
                               2. evals.db  (SQLite: tables runs + cases)
                                      │ read
                                      ▼
                               3. report.py   all the logic:
                                  load_runs()     → rows for one experiment
                                  build_report()  → setups, cell words,
                                                    pass rate, cost, warnings
                                      │ one Python dict ("report data")
                                      ▼
                               4. template.html   only draws, no logic
                                      │
                                      ▼
                                  report.html   (one file, data inside)

  cli.py = the command that runs 3 + 4.
```

**4 rules behind this shape:**

1. **A clear line between your code and the library.**
   - Your code runs the agent and decides PASS/FAIL. The library only saves and shows.
   - **Why:** it works with any harness.
2. **Each part talks to the next through one agreed shape.**
   - Recorder → report: the 2 database tables. Report → page: the report data dict.
   - **Why:** you can change the inside of one part without breaking the others.
3. **All logic in Python. The page only draws.**
   - **Why:** every rule gets a plain pytest test.
4. **Standard library only, and the output is a static file.**
   - **Why:** nothing extra to install, and no server.

**Example: adding something later**
- **An AI judge:** goes in your code. It just sets the verdict, so the library doesn't change.
- **Tokens per case:** a new column in `cases`, a new `EvalLog` argument, and one more field in the panel. That's one small change per part.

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

- Tool names in `expected_tools` and `called` are always **real** names.
- Lists are stored as JSON text. **Why:** 2 simple tables are enough; no extra table for tool calls.

---

## 7. Checks

**You call the recorder with a missing or wrong value** (for example, no `model`, or `passed="yes"` instead of `True`/`False`)
- **What happens:** the recorder raises an error at once, naming the value.
- **Why:** bad data never gets into the file.

**The same case id has a different question in another run**
- **What happens:** the page shows a warning on that row.
- **Why:** someone edited the case, so the runs aren't a fair comparison.

**The file or experiment has no runs**
- **What happens:** the command stops with "no runs found for exp03-tool-choice".
- **Why:** an empty page would be confusing.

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

### 8.2 Score cards (one per setup)

- Passed / judged, for example "9 / 10".
- Cost per run. The total cost is in small text below it.
- "not recorded" if the run has no cost.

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
   - A closed "show answer" link.

**Important:** the page only shows facts that a code check can decide. Nothing grades the answer text.

---

## 9. Exp 03: the first user

Exp 03 uses the library the same way a stranger would. It changes in 4 ways. Its 3 old JSONL logs stay where they are; the page maker never reads them.

1. **Install:** it installs the library from the folder `../agent-eval-dashboard`.
2. **Recorder:** its own log code is replaced with `EvalLog`, writing to `experiment-03-tool-choice/evals.db`. It saves both tool names and the descriptions, for clear and for vague tools. Live progress still prints to the terminal.
3. **Crashes:** each case is wrapped in try/except. A crash calls `log.error(...)`, and the run goes on to the next case.
4. **One command for the full comparison:**
   - `--model` can take several models.
   - New: `--repeat N` runs each model N times.
   - Each (model, repeat) is saved as its own run in the same `evals.db`.

---

## 10. Tests

- [ ] **Recorder:** it saves a correct `runs` row and a correct `cases` row.
- [ ] **Setups:** the same model with 2 labels gives **2 columns**, not 2 repeats.
- [ ] **Cell words:** STABLE, FLAKY, ALWAYS FAILS, PASS and FAIL each show in the right case.
- [ ] **ERROR:** an ERROR run is left out of the pass rate.
- [ ] **Bad value:** the recorder raises an error that names the value.
- [ ] **Filter:** `--experiment` shows only that experiment's runs.
- [ ] **End to end:** a small test database gives an HTML page with the case ids and the setup names.

---

## 11. Not now (later, maybe)

- An AI judge, or grading of answer text.
- Tokens, turns and time per case.
- Hosting, a database server or a web server.
- Multi-agent runs.
- Publishing to PyPI, after Exp 03 works with the library.
- Moving to its own open-source GitHub repo. This **will** happen, after Exp 03 works with it. The license and repo name get decided then.
- Company scale: a shared database server, history views over months, logins, full traces. That's covered by the future "real eval tool" experiment instead.

---

## 12. Folder layout

```
agent-eval-dashboard/
├── pyproject.toml            # adds the "agent-eval-dashboard" command
├── README.md                 # the 4 steps from section 4
├── specs/
│   └── design.md             # this file
├── src/agent_eval_dashboard/
│   ├── __init__.py           # exports EvalLog
│   ├── recorder.py           # Part 1
│   ├── report.py             # Part 2: read, check, group
│   ├── cli.py                # Part 2: the command
│   └── template.html         # Part 3
└── tests/
```
