# Changelog

## 0.4.0 (2026-12-16)

- `run_eval(concurrency=5)` runs up to 5 cases at the same time, for an `async def` agent. The default is 1, as before. If the agent crashes in one case, the others go on.
- The page shows the cases in the order of your list, also when they finish in another order. `evals.db` gets a new column, `position`; older files still open.
- `EvalLog(case_order=[...])` gives the same order when your own loop runs cases at the same time.

## 0.3.0 (2026-12-09)

- The panel of a cell shows what each tool returned (`result` and `error` in `AgentResult.calls`), and the reason in red on FAIL.
- Compare: tick 2 cells to see them side by side. The open panels close and the page scrolls to the compare box.

## 0.2.1 (2026-12-03)

No code changes.

- The PyPI page gets the new README (Features list, demo GIF, docs/ links) and the supported Python versions.
- Examples for the OpenAI Agents SDK and LangGraph, next to the Claude Agent SDK one.

## 0.2.0 (2026-12-03)

- `agent-eval-dashboard demo`: fills a new file with made-up runs and opens the dashboard, so you can see it with no agent and no API key.

## 0.1.0 (2026-12-03)

The first release.

- `run_eval`: run your agent on every case, model and repeat, and save each run to one SQLite file.
- `EvalLog`: save runs yourself when you do not use `run_eval`.
- `agent-eval-dashboard evals.db`: a local dashboard with a run list, a grid of cases × models, and STABLE, FLAKY, ALWAYS FAILS or ERROR in each cell.
- A case panel per cell: each run's tools, answer, reason, tokens, turns and time.
- `-o report.html`: one offline HTML file instead of a server.
- No dependencies: only the Python standard library (Python 3.11 or newer).
- An example with the Claude Agent SDK in `examples/claude-agent-sdk/`.
