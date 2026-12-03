# Example: a Claude Agent SDK agent

A real, runnable example. It tests a tiny shop-support agent on 5 cases, 2 times each.

## What it shows

- `agent.py`: the agent. It is built with the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python).
  It has 2 tools on fake data: `get_order` and `search_help`. No built-in tools (Bash, Read, ...).
- `eval.py`: `my_agent(input, model)` and one `run_eval` call with the built-in check.
- `cases.json`: 5 cases. 2 of them have `"expected_tools": []`: no tool fits, so calling nothing is right.

How the calls are recorded: each tool adds a receipt `{"tool": name, "args": args}` when it really runs.
`my_agent` returns these receipts as `calls`, with the answer, tokens, turns and cost from the SDK's `ResultMessage`.

## Run it

You need [uv](https://docs.astral.sh/uv/) and an Anthropic API key.

**It makes real model calls. They cost money: a few cents for the whole run.**

```
cd examples/claude-agent-sdk
export ANTHROPIC_API_KEY=sk-ant-...
uv run python eval.py
```

`uv run` installs `claude-agent-sdk` and `agent-eval-dashboard` (from GitHub) for this folder only.

It prints one line per case, then a summary. Then open the page:

```
uv run agent-eval-dashboard evals.db
```

## Try next

- More models: `models=["claude-haiku-5-5", "claude-sonnet-5-5"]`.
- More repeats, to find flaky cases: `repeats=3`.
- A vaguer tool description, saved with another `label`, to compare 2 setups.
