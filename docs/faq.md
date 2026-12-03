# FAQ

[← Back to the README](../README.md)

**What if something goes wrong in `run_eval`?**

| What happens | Result |
|---|---|
| A bad case or setting (missing key, duplicate `case_id`, empty `models`, `repeats` below 1) | Stops before any agent call. The message names the case or setting. |
| `my_agent` raises (for example a network error) | That case is `ERROR`, reason `"ExcType: message"`. The run goes on. |
| Args text is not valid JSON (the model cut off its output) | That case is `FAIL`, reason `args not valid JSON: ...`. The run goes on. |
| `my_agent` returns something that is not a valid `AgentResult` | Stops at once. The message names the case. |
| Your `check` raises | Stops at once. The message names the case. |
| Every case in a run is `ERROR` | Prints a warning: "check my_agent". |
| Ctrl+C | Stops. Cases finished so far are kept. |

When a run stops because of a bug in your code, nothing from that run is saved, so a half run never shows up on the page.

**Can I use it in Jupyter?** A normal (sync) agent works. An `async` agent inside an event loop that is already running is not supported yet: `run_eval` raises a clear error.

**My `evals.db` is old.** A file from before tokens, turns and seconds stops with "old evals.db, delete it". There is no migration. A file from before batches still works: its old runs are grouped into batches by experiment + label + harness.

**How do I compare 2 setups of the same model** (for example clear vs vague tool descriptions)? Call `run_eval` twice with 2 labels.

**What is not supported yet?**
- Grading answer text or an AI judge built in. Do it in your own `check=`.
- Per-agent detail for multi-agent workflows. A workflow is saved as one run, with all calls in one list.
- A built-in price table, or ready helpers for each agent framework.
- Hosting, logins, or history over months. Tools like Langfuse, Braintrust or LangSmith do that.
