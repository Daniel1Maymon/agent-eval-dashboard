"""Test the shop agent: my_agent, then one run_eval call with the built-in check.

Run:  uv run --env-file ../../.env python eval.py    (real OpenAI calls, costs a few cents)
Page: uv run agent-eval-dashboard evals.db
"""

from agent_eval_dashboard import AgentResult, run_eval
from agents import ToolCallItem

import agent


async def my_agent(input, model):
    result = await agent.run_agent(input, model)
    # Every tool call the model made is a ToolCallItem. Its args are JSON text; run_eval parses them.
    calls = [{"tool": item.raw_item.name, "args": item.raw_item.arguments}
             for item in result.new_items if isinstance(item, ToolCallItem)]
    usage = result.context_wrapper.usage
    return AgentResult(calls=calls, answer=str(result.final_output or ""),
                       tokens=usage.total_tokens, turns=usage.requests)


if __name__ == "__main__":
    run_eval(
        experiment="shop-agent",
        label="first try",
        cases="cases.json",
        agent=my_agent,
        models=["gpt-5.4-mini"],
        repeats=2,
        tools=agent.TOOLS,
        harness="openai-agents-sdk",
        system_prompt=agent.SYSTEM_PROMPT,
    )
