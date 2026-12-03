"""Test the shop agent: my_agent, then one run_eval call with the built-in check.

Run:  uv run --env-file ../../.env python eval.py    (real OpenAI calls, costs a few cents)
Page: uv run agent-eval-dashboard evals.db
"""

from agent_eval_dashboard import AgentResult, run_eval
from langchain_core.messages import AIMessage

import agent


def my_agent(input, model):
    state = agent.run_agent(input, model)
    replies = [m for m in state["messages"] if isinstance(m, AIMessage)]   # one per model call
    calls = [{"tool": c["name"], "args": c["args"]} for m in replies for c in m.tool_calls]
    tokens = sum((m.usage_metadata or {}).get("total_tokens", 0) for m in replies)
    return AgentResult(calls=calls, answer=replies[-1].text if replies else "",
                       tokens=tokens, turns=len(replies))


if __name__ == "__main__":
    run_eval(
        experiment="shop-agent",
        label="first try",
        cases="cases.json",
        agent=my_agent,
        models=["gpt-5.4-mini", "gpt-5.4-nano"],
        repeats=3,
        tools=agent.TOOLS,
        harness="langgraph",
        system_prompt=agent.SYSTEM_PROMPT,
    )
