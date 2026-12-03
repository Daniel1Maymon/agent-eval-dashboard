"""A tiny shop-support agent built with the OpenAI Agents SDK.

It has two read-only tools on fake data: get_order and search_help.
This file is only the agent. It knows nothing about tests. (The test is in eval.py.)
"""

from __future__ import annotations

import json

from agents import Agent, RunResult, Runner, function_tool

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


@function_tool(description_override=TOOLS[0]["description"])
def get_order(order_id: str) -> str:
    return json.dumps(ORDERS.get(order_id, "not found"))


@function_tool(description_override=TOOLS[1]["description"])
def search_help(query: str) -> str:
    words = query.lower()
    return json.dumps([a for a in HELP if any(k in words for k in a["keywords"])])


async def run_agent(question: str, model: str) -> RunResult:
    """One fresh run that answers one question."""
    agent = Agent(name="shop support", instructions=SYSTEM_PROMPT, model=model,
                  tools=[get_order, search_help])
    return await Runner.run(agent, question, max_turns=5)
