"""agent-eval-dashboard: save agent test results, then see them on one page."""

from agent_eval_dashboard.recorder import EvalLog
from agent_eval_dashboard.runner import AgentResult, run_eval

__all__ = ["AgentResult", "EvalLog", "run_eval"]
