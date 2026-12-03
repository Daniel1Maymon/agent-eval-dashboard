# Example: a LangGraph agent

A real, runnable example. It tests a tiny shop-support agent on 7 cases, 3 times each, with 2 models side by side.
It is the same agent, tools and cases as the [Claude Agent SDK example](../claude-agent-sdk/), so the pages can be compared.

## What it shows

- `agent.py`: the agent. It is built with LangChain's `create_agent`, which runs on [LangGraph](https://github.com/langchain-ai/langgraph), with an OpenAI model.
  It has 2 tools on fake data: `get_order` and `search_help`.
- `eval.py`: `my_agent(input, model)` and one `run_eval` call with the built-in check.
- `cases.json`: 7 cases. 2 of them have `"expected_tools": []`: no tool fits, so calling nothing is right.
  c06 and c07 are traps: they need both tools, and models often skip `search_help` and answer from memory.
  Expect red ALWAYS FAILS or FLAKY cells there: that is what the page is for.

How the calls are recorded: the graph returns all its messages. Each `AIMessage` is one model call,
and its `tool_calls` are the tools it asked for. `my_agent` collects them as `{"tool": name, "args": args}`,
with the last message as the answer and tokens from each message's `usage_metadata`.
There is no cost: LangGraph does not report it. Work it out from tokens and your prices if you want it.

## Run it

You need [uv](https://docs.astral.sh/uv/) and an OpenAI API key.

**It makes real model calls. They cost money: a few cents for the whole run.**

```
cd examples/langgraph
export OPENAI_API_KEY=sk-...
uv run python eval.py
```

(Working in this repo? Put the key in `.env` at the repo root and run `uv run --env-file ../../.env python eval.py`.)

`uv run` installs `langchain`, `langchain-openai`, `langgraph` and `agent-eval-dashboard` for this folder only.

It prints one line per case, then a summary. Then open the page:

```
uv run agent-eval-dashboard evals.db
```

## Try next

- Another model: add `"gpt-5.4"` to `models`.
- More repeats, to catch rarer flaky cases: `repeats=5`.
- A vaguer tool description, saved with another `label`, to compare 2 setups.
