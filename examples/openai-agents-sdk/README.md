# Example: an OpenAI Agents SDK agent

A real, runnable example. It tests a tiny shop-support agent on 5 cases, 2 times each.
It is the same agent, tools and cases as the [Claude Agent SDK example](../claude-agent-sdk/), so the pages can be compared.

## What it shows

- `agent.py`: the agent. It is built with the [OpenAI Agents SDK](https://github.com/openai/openai-agents-python).
  It has 2 tools on fake data: `get_order` and `search_help`.
- `eval.py`: `my_agent(input, model)` and one `run_eval` call with the built-in check.
- `cases.json`: 5 cases. 2 of them have `"expected_tools": []`: no tool fits, so calling nothing is right.

How the calls are recorded: every tool call the model makes is a `ToolCallItem` in `result.new_items`.
`my_agent` turns each one into `{"tool": name, "args": args}`, with the answer, tokens and turns from `result.context_wrapper.usage`.
There is no cost: the SDK does not report it. Work it out from tokens and your prices if you want it.

## Run it

You need [uv](https://docs.astral.sh/uv/) and an OpenAI API key.

**It makes real model calls. They cost money: a few cents for the whole run.**

```
cd examples/openai-agents-sdk
export OPENAI_API_KEY=sk-...
uv run python eval.py
```

(Working in this repo? Put the key in `.env` at the repo root and run `uv run --env-file ../../.env python eval.py`.)

`uv run` installs `openai-agents` and `agent-eval-dashboard` for this folder only.

It prints one line per case, then a summary. Then open the page:

```
uv run agent-eval-dashboard evals.db
```

## Try next

- More models: `models=["gpt-5.4-mini", "gpt-5.4"]`.
- More repeats, to find flaky cases: `repeats=3`.
- A vaguer tool description, saved with another `label`, to compare 2 setups.
