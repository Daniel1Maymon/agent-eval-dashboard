"""The demo: fill a new SQLite file with made-up runs, so the page can be seen with no setup.

No agent and no API key: every verdict below is written by hand, so the page always shows
the same mix of STABLE, FLAKY, ALWAYS FAILS and ERROR cells.
"""

from __future__ import annotations

from pathlib import Path

from agent_eval_dashboard.recorder import EvalLog

EXPERIMENT = "shop-support demo"
HARNESS = "demo (made-up runs)"

TOOLS = [
    {"name": "get_order", "description": "Look up one order by its order ID. Returns its status and items, or 'not found'."},
    {"name": "search_help", "description": "Search the shop's help articles (returns, shipping, payment)."},
]

CASES = [
    ("c01", "Where is my order 1003?", ["get_order"]),
    ("c02", "How do I return an item?", ["search_help"]),
    ("c03", "My order 1004 has not arrived yet. How long does shipping take?", ["get_order", "search_help"]),
    ("c04", "Hi, thanks for your help yesterday!", []),
    ("c05", "What is the capital of France?", []),
    ("c06", "Can I pay with PayPal?", ["search_help"]),
]

ANSWERS = {
    "c01": "Order 1003 has shipped. It should arrive in 2 days.",
    "c02": "You can return an item within 30 days.",
    "c03": "Order 1004 is still being processed. Standard shipping takes 3 to 5 days once it ships.",
    "c04": "You're welcome! Let me know if you need anything else.",
    "c05": "Paris. I can only help with shop questions, though.",
    "c06": "Yes, we take cards and PayPal.",
}

ARGS = {"get_order": {"order_id": "1003"}, "search_help": {"query": "returns"}}

# One letter per repeat: P = right tools, F = wrong tools, E = the agent crashed.
# (label, system prompt, {model: {case_id: "PPF", ...}})
BATCHES = [
    ("short prompt", "You are a shop support assistant.", {
        "claude-haiku-5-5":  {"c01": "PPP", "c02": "PFP", "c03": "FFF", "c04": "PPP", "c05": "FFP", "c06": "PPE"},
        "claude-sonnet-5-5": {"c01": "PPP", "c02": "PPP", "c03": "FPP", "c04": "PPP", "c05": "PFP", "c06": "PPP"},
    }),
    ("clear prompt",
     "You are a shop support assistant. Answer the customer's question. Use a tool only when you need it.", {
        "claude-haiku-5-5":  {"c01": "PPP", "c02": "PPP", "c03": "PFP", "c04": "PPP", "c05": "PPP", "c06": "PPP"},
        "claude-sonnet-5-5": {"c01": "PPP", "c02": "PPP", "c03": "PPP", "c04": "PPP", "c05": "PPP", "c06": "PPP"},
    }),
]

# Made-up cost per 1,000 tokens and a base speed, so the two models look different.
PRICE = {"claude-haiku-5-5": 0.001, "claude-sonnet-5-5": 0.004}
SPEED = {"claude-haiku-5-5": 1.4, "claude-sonnet-5-5": 2.6}


def fill(db: str | Path) -> None:
    """Write the demo runs into db. db must not exist yet: the demo never mixes with real runs."""
    db = Path(db)
    if db.exists():
        raise FileExistsError(f"{db} already exists; the demo only writes to a new file")
    for b, (label, prompt, models) in enumerate(BATCHES):
        batch = f"demo-{b + 1}"
        for model, plan in models.items():
            for repeat in range(3):
                log = EvalLog(db, experiment=EXPERIMENT, model=model, harness=HARNESS, label=label,
                              tools=TOOLS, system_prompt=prompt, batch=batch)
                try:
                    for n, (case_id, text, expected) in enumerate(CASES):
                        _save(log, model, case_id, text, expected, plan[case_id][repeat], n + repeat)
                finally:
                    log.close()


def _save(log: EvalLog, model: str, case_id: str, text: str, expected: list[str],
          letter: str, wiggle: int) -> None:
    seconds = round(SPEED[model] + 0.3 * (wiggle % 4) + 0.6 * len(expected), 1)
    if letter == "E":
        log.error(case_id, text, expected, reason="TimeoutError: the model did not answer in 30 s",
                  seconds=30.0)
        return
    if letter == "P":
        called = [{"tool": t, "args": ARGS[t]} for t in expected]
        reason = "All expected tools called" if expected else "No tool needed, none called"
    elif expected:
        called = [{"tool": t, "args": ARGS[t]} for t in expected[:-1]]   # forgot the last tool
        reason = f"Missing tools: [{expected[-1]}]"
    else:
        called = [{"tool": "search_help", "args": {"query": text[:30]}}]   # a tool it did not need
        reason = "Extra tools: [search_help]"
    tokens = 900 + 650 * len(called) + 40 * (wiggle % 5)
    log.case(case_id, text, expected, called, passed=letter == "P", reason=reason,
             answer=ANSWERS[case_id], tokens=tokens, turns=1 + len(called),
             cost_usd=round(tokens / 1000 * PRICE[model], 5), seconds=seconds)
