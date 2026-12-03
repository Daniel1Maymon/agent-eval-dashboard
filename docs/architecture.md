# Architecture

[← Back to the README](../README.md)

```text
 src/agent_eval_dashboard/
   runner.py      run_eval + AgentResult: the loop, timing, crash handling,
                  cleaning the calls, the built-in check
   recorder.py    EvalLog: writes runs and cases into evals.db
   report.py      reads evals.db, groups runs into batches, works out every
                  word, score and average (all the logic)
   template.html  the page: plain HTML/CSS/JS, only draws, no logic
   server.py      the local server: one page at "/", made again on every refresh
   cli.py         the agent-eval-dashboard command: server, or -o file
```

**evals.db** has 2 tables:

```text
 runs   (one row per model × repeat)        cases  (one row per case, per run)
 ─────────────────────────────────          ─────────────────────────────────
 run_id      ◀──────────────────────────────  run_id
 batch_id    (one per run_eval call)          case_id, input, expected_tools
 created_at                                   called      (tool calls, JSON)
 experiment, model, label, harness            verdict     PASS / FAIL / ERROR
 system_prompt, tools (JSON)                  reason, answer
                                              cost_usd, tokens, turns, seconds
                                              saved_at    (for "last case saved … ago")
```

**The rules:**

- **Standard library only.** Installing it adds nothing else to your project.
- **The viewer never writes the file.** It opens `evals.db` read-only.
- **Localhost only.** The server listens on `127.0.0.1`, serves only `/`, and answers only `GET`.
- **The page is rebuilt on every refresh.** The server and the `-o` file show the exact same page.
