"""A tiny shop-support agent built with the Claude Agent SDK.

It has two read-only tools on fake data: get_order and search_help.
This file is only the agent. It knows nothing about tests. (The test is in eval.py.)
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, create_sdk_mcp_server, query, tool

SYSTEM_PROMPT = "You are a shop support assistant. Answer the customer's question. Use a tool only when you need it."

TOOLS = [
    {"name": "get_order", "description": "Look up one order by its order ID. Returns its status and items, or 'not found'."},
    {"name": "search_help", "description": "Search the shop's help articles (returns, shipping, payment). Returns the matching articles."},
]

# Fake shop data.
ORDERS = {
    "1003": {"status": "shipped", "items": ["blue mug"], "eta": "2 days"},
    "1004": {"status": "processing", "items": ["desk lamp", "bulb"]},
}
HELP = [
    {"title": "Returns", "keywords": ["return", "refund"], "text": "You can return an item within 30 days."},
    {"title": "Shipping", "keywords": ["ship", "deliver"], "text": "Standard shipping takes 3 to 5 days."},
    {"title": "Payment", "keywords": ["pay", "card"], "text": "We take cards and PayPal."},
]


def build_tools(on_call: Callable[[str, dict, Any], None]) -> list:
    """The agent's tools. on_call(name, args, result) runs each time a tool really runs."""

    @tool("get_order", TOOLS[0]["description"], {"order_id": str})
    async def get_order(args: dict[str, Any]) -> dict[str, Any]:
        order = ORDERS.get(str(args["order_id"]), "not found")
        on_call("get_order", args, order)
        return {"content": [{"type": "text", "text": json.dumps(order)}]}

    @tool("search_help", TOOLS[1]["description"], {"query": str})
    async def search_help(args: dict[str, Any]) -> dict[str, Any]:
        words = str(args["query"]).lower()
        matches = [a for a in HELP if any(k in words for k in a["keywords"])]
        on_call("search_help", args, matches)
        return {"content": [{"type": "text", "text": json.dumps(matches)}]}

    return [get_order, search_help]


async def run_agent(question: str, model: str, tools: list) -> ResultMessage:
    """One fresh Claude session that answers one question. Returns the final ResultMessage."""
    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        model=model,
        tools=[],  # no built-in tools (Bash, Read, ...): only the shop tools below
        mcp_servers={"shop": create_sdk_mcp_server(name="shop", tools=tools)},
        allowed_tools=[f"mcp__shop__{t['name']}" for t in TOOLS],
        permission_mode="dontAsk",
        max_turns=5,
        setting_sources=[],
        strict_mcp_config=True,
    )
    result = None
    async for message in query(prompt=question, options=options):
        if isinstance(message, ResultMessage):
            result = message
    if result is None:
        raise RuntimeError("the session ended without a ResultMessage")
    return result
