"""Test the shop agent: my_agent, then one run_eval call with the built-in check.

Run:  uv run python eval.py               (real Claude calls, costs a few cents)
Page: uv run agent-eval-dashboard evals.db
"""

from agent_eval_dashboard import AgentResult, run_eval

import agent


async def my_agent(input, model):
    calls = []  # each tool leaves a receipt here when it really runs
    tools = agent.build_tools(
        on_call=lambda name, args, result: calls.append({"tool": name, "args": args, "result": result}))
    out = await agent.run_agent(input, model, tools)
    usage = out.usage or {}
    tokens = sum(int(usage.get(k) or 0) for k in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
    return AgentResult(calls=calls, answer=out.result or "", tokens=tokens,
                       turns=out.num_turns, cost_usd=out.total_cost_usd)


if __name__ == "__main__":
    run_eval(
        experiment="shop-agent",
        label="first try",
        cases="cases.json",
        agent=my_agent,
        models=["claude-haiku-5-5"],
        repeats=2,
        tools=agent.TOOLS,
        harness="claude-agent-sdk",
        system_prompt=agent.SYSTEM_PROMPT,
    )
