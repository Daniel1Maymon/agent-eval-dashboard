"""A tiny shop-support agent built with LangGraph (through LangChain's create_agent).

It has two read-only tools on fake data: get_order and search_help.
This file is only the agent. It knows nothing about tests. (The test is in eval.py.)
"""

from __future__ import annotations

import json

from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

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


@tool(description=TOOLS[0]["description"])
def get_order(order_id: str) -> str:
    return json.dumps(ORDERS.get(order_id, "not found"))


@tool(description=TOOLS[1]["description"])
def search_help(query: str) -> str:
    words = query.lower()
    return json.dumps([a for a in HELP if any(k in words for k in a["keywords"])])


def run_agent(question: str, model: str) -> dict:
    """One fresh run that answers one question. Returns the final graph state (its "messages")."""
    graph = create_agent(ChatOpenAI(model=model), tools=[get_order, search_help], system_prompt=SYSTEM_PROMPT)
    return graph.invoke({"messages": [{"role": "user", "content": question}]}, {"recursion_limit": 10})
