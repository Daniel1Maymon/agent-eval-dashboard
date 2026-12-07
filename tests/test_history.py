"""Tests for run history: batches when saving and reading, and the page data (spec 10.3, T67-T86).

New names (build_page, EvalLog(batch=...)) are imported inside each test, so a missing one
fails only the tests that need it.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from importlib import resources
from pathlib import Path

import pytest
from conftest import MID_SCHEMA, NEW_SCHEMA, TOOLS, columns, insert_run, make_db, page_data

from agent_eval_dashboard import cli
from agent_eval_dashboard.report import load_runs

NOW = datetime(2026, 12, 2, 18, 0, 0, tzinfo=UTC)
STAMP = "%Y-%m-%dT%H:%M:%SZ"

CASES = [{"case_id": "c01", "input": "Where is my order 1003?", "expected_tools": ["get_order"]},
         {"case_id": "c02", "input": "Hi there", "expected_tools": []}]


def page(db: Path, experiment: str | None = None, now: datetime = NOW) -> dict:
    from agent_eval_dashboard.report import build_page

    return build_page(load_runs(db, experiment), title="t", now=now)


def rows(db: Path, table: str) -> list[dict]:
    if not Path(db).exists():
        return []
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        found = [dict(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
    except sqlite3.OperationalError:   # no such table
        found = []
    conn.close()
    return found


def batch_runs(batch: dict) -> int:
    return sum(s["runs"] for s in batch["report"]["setups"])


def eval_once(db: Path, models=("m1",), repeats: int = 1, label: str = "clear", cases=CASES,
              agent=None, experiment: str = "exp-a") -> dict:
    from agent_eval_dashboard import AgentResult, run_eval

    expected = {c["input"]: c["expected_tools"] for c in cases}

    def perfect(input, model):
        return AgentResult(calls=[{"tool": t, "args": {}} for t in expected[input]], answer="ok")

    return run_eval(experiment=experiment, label=label, cases=cases, agent=agent or perfect,
                    models=list(models), repeats=repeats, tools=TOOLS, harness="fake", db=str(db))


def eval_log(db: Path, **kwargs):
    from agent_eval_dashboard import EvalLog

    args = dict(db=db, experiment="exp-a", model="haiku", harness="sdk", label="clear", tools=TOOLS)
    args.update(kwargs)
    return EvalLog(**args)


# ---------------------------------------------------------------- Batches: saving


def test_t67_run_eval_gives_every_run_one_batch_id(db: Path) -> None:
    eval_once(db, models=("m1", "m2"), repeats=2)
    batch_ids = [r["batch_id"] for r in rows(db, "runs")]
    assert len(batch_ids) == 4
    assert len(set(batch_ids)) == 1
    assert batch_ids[0] is not None


def test_t68_run_eval_twice_same_label_gives_two_batches(db: Path) -> None:
    eval_once(db, label="clear")
    eval_once(db, label="clear")
    batch_ids = [r["batch_id"] for r in rows(db, "runs")]
    assert len(batch_ids) == 2 and batch_ids[0] != batch_ids[1]
    assert None not in batch_ids
    assert len(page(db)["batches"]) == 2


def test_t69_two_evallogs_without_batch_get_two_batches(db: Path) -> None:
    for _ in range(2):
        log = eval_log(db)
        log.case("c01", "q", ["get_order"], [{"tool": "get_order", "args": {}}], passed=True, reason="ok")
        log.close()
    batch_ids = [r["batch_id"] for r in rows(db, "runs")]
    assert len(batch_ids) == 2
    assert None not in batch_ids
    assert batch_ids[0] != batch_ids[1]
    assert len(page(db)["batches"]) == 2


def test_t70_two_evallogs_with_same_batch_are_one_batch(db: Path) -> None:
    for model in ("haiku", "sonnet"):
        log = eval_log(db, model=model, batch="b1")
        log.case("c01", "q", ["get_order"], [{"tool": "get_order", "args": {}}], passed=True, reason="ok")
        log.close()
    assert [r["batch_id"] for r in rows(db, "runs")] == ["b1", "b1"]
    batches = page(db)["batches"]
    assert len(batches) == 1
    assert batches[0]["id"] == "b1"


@pytest.mark.parametrize("bad", [pytest.param("", id="T71-empty"), pytest.param(5, id="T71-int")])
def test_t71_bad_batch_names_batch_and_saves_nothing(db: Path, bad: object) -> None:
    with pytest.raises(ValueError, match="batch"):
        eval_log(db, batch=bad)
    assert rows(db, "runs") == []
    assert rows(db, "cases") == []


def test_t72_case_and_error_rows_have_saved_at_in_utc_form(db: Path) -> None:
    log = eval_log(db)
    log.case("c01", "q", ["get_order"], [{"tool": "get_order", "args": {}}], passed=True, reason="ok")
    log.error("c02", "q2", ["get_order"], reason="TimeoutError: slow")
    log.close()
    saved = [r["saved_at"] for r in rows(db, "cases")]
    assert len(saved) == 2
    for value in saved:
        assert value is not None and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value), value


def test_t73_recorder_adds_new_columns_to_older_supported_file(db: Path) -> None:
    make_db(db, MID_SCHEMA)
    insert_run(db, "old-1")
    insert_run(db, "old-2")

    log = eval_log(db)
    log.case("c01", "q", ["get_order"], [{"tool": "get_order", "args": {}}], passed=True, reason="ok")
    log.close()

    assert "batch_id" in columns(db, "runs")
    assert "saved_at" in columns(db, "cases")
    runs = rows(db, "runs")
    assert [r["run_id"] for r in runs[:2]] == ["old-1", "old-2"]
    assert [r["batch_id"] for r in runs[:2]] == [None, None]
    assert runs[2]["batch_id"] is not None
    cases = rows(db, "cases")
    assert len(cases) == 3
    assert [c["saved_at"] for c in cases[:2]] == [None, None]


# ---------------------------------------------------------------- Batches: reading


def test_t74_reader_reads_older_supported_file_and_adds_nothing(db: Path) -> None:
    make_db(db, MID_SCHEMA)
    insert_run(db, "old-1")
    insert_run(db, "old-2")
    batches = page(db)["batches"]
    assert len(batches) == 1
    assert "batch_id" not in columns(db, "runs")
    assert "saved_at" not in columns(db, "cases")


def test_t75_three_old_runs_in_a_row_are_one_legacy_batch(db: Path) -> None:
    make_db(db, MID_SCHEMA)
    for n in (1, 2, 3):
        insert_run(db, f"old-{n}")
    (batch,) = page(db)["batches"]
    assert batch["id"] == "legacy-old-1"
    assert batch_runs(batch) == 3


def test_t76_old_runs_with_labels_a_b_a_are_three_batches(db: Path) -> None:
    make_db(db, MID_SCHEMA)
    for n, label in enumerate(("A", "B", "A"), start=1):
        insert_run(db, f"old-{n}", label=label)
    batches = page(db)["batches"]
    assert len(batches) == 3
    assert {b["id"] for b in batches} == {"legacy-old-1", "legacy-old-2", "legacy-old-3"}


def test_t77_old_runs_are_grouped_before_the_experiment_filter(db: Path, tmp_path: Path) -> None:
    make_db(db, MID_SCHEMA)
    for n, experiment in enumerate(("A", "B", "A"), start=1):
        insert_run(db, f"old-{n}", experiment=experiment)
    out = tmp_path / "report.html"
    assert cli.main([str(db), "--experiment", "A", "-o", str(out)]) == 0
    batches = page_data(out.read_text(encoding="utf-8"))["batches"]
    assert len(batches) == 2
    assert {b["id"] for b in batches} == {"legacy-old-1", "legacy-old-3"}


def test_t78_batches_are_newest_first(db: Path, add_run) -> None:
    for batch in ("b1", "b2", "b3"):
        add_run({"c01": "PASS"}, batch=batch)
    assert [b["id"] for b in page(db)["batches"]] == ["b3", "b2", "b1"]


def test_t79_same_setup_in_two_batches_never_mixes(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, batch="b1")
    add_run({"c01": "FAIL"}, batch="b2")
    by_id = {b["id"]: b for b in page(db)["batches"]}
    first, second = by_id["b1"]["report"], by_id["b2"]["report"]
    assert first["cases"][0]["cells"][0]["word"] == "PASS"
    assert second["cases"][0]["cells"][0]["word"] == "FAIL"
    assert (first["setups"][0]["passed"], first["setups"][0]["judged"]) == (1, 1)
    assert (second["setups"][0]["passed"], second["setups"][0]["judged"]) == (0, 1)


def test_t80_show_experiment_only_when_two_experiments(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a", batch="b1")
    add_run({"c01": "PASS"}, experiment="exp-a", batch="b2")
    assert page(db)["show_experiment"] is False
    add_run({"c01": "PASS"}, experiment="exp-b", batch="b3")
    assert page(db)["show_experiment"] is True


@pytest.mark.parametrize("ago, text", [
    pytest.param(timedelta(seconds=12), "last case saved 12 s ago", id="T81-12s"),
    pytest.param(timedelta(minutes=4, seconds=30), "last case saved 4 min ago", id="T81-4min30s"),
    pytest.param(timedelta(hours=3), "last case saved 3 h ago", id="T81-3h"),
    pytest.param(timedelta(hours=50), "last case saved 2 d ago", id="T81-50h"),
])
def test_t81_last_saved_text_from_newest_saved_at(db: Path, ago: timedelta, text: str) -> None:
    make_db(db, NEW_SCHEMA)
    created = (NOW - ago - timedelta(hours=1)).strftime(STAMP)
    insert_run(db, "r1", created_at=created, batch_id="b1", saved_at=(NOW - ago - timedelta(hours=1)).strftime(STAMP))
    insert_run(db, "r2", created_at=created, batch_id="b1", saved_at=(NOW - ago).strftime(STAMP))  # the newest
    (batch,) = page(db)["batches"]
    assert batch["last_saved"] == text


def test_t81_last_saved_falls_back_to_created_at_for_old_rows(db: Path) -> None:
    make_db(db, MID_SCHEMA)   # no saved_at column: every row reads as NULL
    insert_run(db, "old-1", created_at=(NOW - timedelta(seconds=12)).strftime(STAMP))
    (batch,) = page(db)["batches"]
    assert batch["last_saved"] == "last case saved 12 s ago"


def test_t82_batch_head_fields(db: Path) -> None:
    cases = [{"case_id": f"c{n:02d}", "input": f"question {n}", "expected_tools": ["get_order"]}
             for n in range(1, 16)]
    from agent_eval_dashboard import AgentResult

    def agent(input, model):
        if model == "opus" and input == "question 1":
            return AgentResult(calls=[], answer="no")   # opus fails c01 on every repeat
        return AgentResult(calls=[{"tool": "get_order", "args": {}}], answer="ok")

    eval_once(db, models=("haiku", "sonnet", "opus"), repeats=3, label="clear tools", cases=cases, agent=agent)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE runs SET created_at = '2026-12-02T17:12:30Z' WHERE rowid = (SELECT MIN(rowid) FROM runs)")
    conn.commit()
    conn.close()

    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    try:
        (batch,) = page(db)["batches"]
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()

    assert batch["label"] == "clear tools"
    assert batch["experiment"] == "exp-a"
    assert len(batch["models"]) == 3
    # name: the spec says only "name"; accept the model name or the setup name ("haiku · clear tools").
    assert [m["name"].split(" · ")[0] for m in batch["models"]] == ["haiku", "sonnet", "opus"]
    assert [(m["passed"], m["judged"]) for m in batch["models"]] == [(45, 45), (45, 45), (42, 45)]
    assert batch["repeats"] == 3
    assert batch["cases"] == 15
    assert batch["when"] == "Dec 2, 17:12"


# ---------------------------------------------------------------- The page


def test_t83_offline_file_holds_every_batch_and_filters_by_experiment(db: Path, add_run, tmp_path: Path) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a", batch="b1")
    add_run({"c02": "FAIL"}, experiment="exp-a", batch="b2")
    add_run({"c03": "PASS"}, experiment="exp-b", batch="b3")

    out = tmp_path / "all.html"
    assert cli.main([str(db), "-o", str(out)]) == 0
    data = page_data(out.read_text(encoding="utf-8"))
    by_id = {b["id"]: b for b in data["batches"]}
    assert set(by_id) == {"b1", "b2", "b3"}
    assert [c["case_id"] for c in by_id["b1"]["report"]["cases"]] == ["c01"]
    assert [c["case_id"] for c in by_id["b2"]["report"]["cases"]] == ["c02"]

    out = tmp_path / "a.html"
    assert cli.main([str(db), "--experiment", "exp-a", "-o", str(out)]) == 0
    data = page_data(out.read_text(encoding="utf-8"))
    assert {b["id"] for b in data["batches"]} == {"b1", "b2"}
    assert data["title"] == "exp-a"


def template_text() -> str:
    return resources.files("agent_eval_dashboard").joinpath("template.html").read_text(encoding="utf-8")


def test_t84_unknown_hash_falls_back_to_newest_batch(db: Path, add_run, tmp_path: Path) -> None:
    for batch in ("b1", "b2"):
        add_run({"c01": "PASS"}, batch=batch)
    out = tmp_path / "report.html"
    assert cli.main([str(db), "-o", str(out)]) == 0
    data = page_data(out.read_text(encoding="utf-8"))
    assert data["batches"][0]["id"] == "b2"
    assert {b["id"] for b in data["batches"]} == {"b1", "b2"}

    template = template_text()
    assert "location.hash" in template
    assert "batches[0]" in template


def test_t85_template_cells_are_buttons_not_rows(db: Path) -> None:
    template = template_text()
    buttons = re.findall(r"<button\b[^>]*>", template)
    assert any("data-case" in b and "data-col" in b for b in buttons), buttons
    for tr in re.findall(r"<tr\b[^>]*>", template):
        assert 'role="button"' not in tr and "tabindex" not in tr, tr
    assert "[data-col]" in template
    assert 'closest("tr.fq")' not in template and "closest('tr.fq')" not in template
    assert "Click a row" not in template
    assert "Click a cell to see its runs." in template


def test_t86_each_cell_holds_only_its_own_setups_runs(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, model="haiku", batch="b1")
    add_run({"c01": "PASS"}, model="haiku", batch="b1")
    add_run({"c01": "FAIL"}, model="sonnet", batch="b1")
    (batch,) = page(db)["batches"]
    report = batch["report"]
    assert [s["model"] for s in report["setups"]] == ["haiku", "sonnet"]
    cells = report["cases"][0]["cells"]
    assert [r["verdict"] for r in cells[0]["results"]] == ["PASS", "PASS"]
    assert [r["verdict"] for r in cells[1]["results"]] == ["FAIL"]


# ---------------------------------------------------------------- Review findings (2026-12-02)


def test_t75_run_with_batch_id_ends_legacy_batch(db: Path) -> None:
    """6.1: "a run with a batch_id" ends a legacy batch, so a NULL run after it starts a new one."""
    make_db(db, NEW_SCHEMA)
    for n, batch_id in enumerate((None, None, "b1", None), start=1):
        insert_run(db, f"r{n}", created_at=f"2026-12-01T10:0{n}:00Z", batch_id=batch_id)
    batches = page(db)["batches"]
    assert len(batches) == 3, [b["id"] for b in batches]
    by_id = {b["id"]: b for b in batches}
    assert set(by_id) == {"legacy-r1", "b1", "legacy-r4"}
    assert batch_runs(by_id["legacy-r1"]) == 2
    assert batch_runs(by_id["b1"]) == 1
    assert batch_runs(by_id["legacy-r4"]) == 1


def test_t73_two_recorders_opening_old_file_at_once(db: Path, monkeypatch) -> None:
    """Two EvalLogs open a pre-batch_id file at the same moment. Forced interleaving: right after
    this EvalLog reads the runs column list, another connection adds batch_id. It must still open."""
    from agent_eval_dashboard import recorder

    make_db(db, MID_SCHEMA)
    insert_run(db, "old-1")
    real_connect = sqlite3.connect
    fired: list[str] = []

    class Rows(list):
        def fetchall(self):
            return list(self)

        def fetchone(self):
            return self[0] if self else None

    class RacingConn(sqlite3.Connection):
        def execute(self, sql, *args):
            cur = super().execute(sql, *args)
            if not fired and "table_info" in sql and "runs" in sql:
                stale = Rows(cur.fetchall())   # read now: the cursor is lazy
                fired.append(sql)
                other = real_connect(db, timeout=0)
                try:   # the other recorder wins the race
                    other.execute("ALTER TABLE runs ADD COLUMN batch_id TEXT")
                    other.commit()
                except sqlite3.OperationalError as e:   # a fix that holds a write lock here is fine
                    if "locked" not in str(e):
                        raise
                finally:
                    other.close()
                return stale
            return cur

    def racing_connect(*args, **kwargs):
        kwargs.setdefault("factory", RacingConn)
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(recorder.sqlite3, "connect", racing_connect)
    try:
        log = eval_log(db)
    finally:
        monkeypatch.setattr(recorder.sqlite3, "connect", real_connect)
    assert fired, "the race hook never ran: the test proves nothing"
    log.case("c01", "q", ["get_order"], [{"tool": "get_order", "args": {}}], passed=True, reason="ok")
    log.close()
    run_columns = [row[1] for row in real_connect(db).execute("PRAGMA table_info(runs)")]
    assert run_columns.count("batch_id") == 1
    assert len(rows(db, "runs")) == 2


HOSTILE = '<img src=x onerror=alert(1)>'
TEXT_FIELDS = ("answer", "reason", "label", "id", "experiment", "name", "tool", "harness", "input",
               "case_id", "description", "system_prompt", "shown_name", "verdict", "when", "last_saved")


def test_t85_page_escapes_db_text() -> None:
    """Every db text field is put into the HTML through esc(); turns (a number the db may hold as
    text) goes through Number() or esc()."""
    template = template_text()
    assert "const esc = " in template
    bare = re.findall(r"\$\{\s*((?:\w+\.)*(?:" + "|".join(TEXT_FIELDS) + r"))\s*\}", template)
    bare += re.findall(r"\$\{\s*([kv])\s*\}", template)   # tool arg key / value
    assert bare == [], f"db text put into HTML without esc(): {bare}"

    (plural_body,) = re.findall(r"const plural = \(n, one, many\) => (.*);", template)
    turns_call = re.search(r"plural\(([^,]*r\.turns[^,]*),", template)
    assert turns_call, "turns is no longer shown with plural(): update this test"
    safe_body = "${n}" not in plural_body and ("Number(n)" in plural_body or "esc(n)" in plural_body)
    safe_call = turns_call.group(1).strip().startswith(("Number(", "esc("))
    assert safe_body or safe_call, f"turns reaches the HTML raw: plural is {plural_body!r}, call {turns_call.group(0)!r}"


# No alert(): a dialog would stall headless Chrome when the escaping is broken.
CHROME_HOSTILE = "<img src=x onerror=document.title=1337>"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

PROBE = """<script>
(() => {
  let maxImg = document.querySelectorAll("img").length, panels = 0;
  const look = () => { maxImg = Math.max(maxImg, document.querySelectorAll("img").length); };
  for (const b of P.batches) {
    history.replaceState(null, "", "#batch=" + encodeURIComponent(b.id));
    state.open.clear(); draw(); look();
    const n = document.querySelectorAll("button[data-col]").length;
    for (let i = 0; i < n; i++) {
      state.open.clear(); draw();
      document.querySelectorAll("button[data-col]")[i].click();
      panels += document.querySelectorAll(".panel").length;
      document.querySelectorAll(".ansbtn, .cfgbtn, .ell").forEach(x => x.click());
      look();
    }
  }
  const pre = document.createElement("pre");
  pre.id = "probe";
  pre.textContent = "IMG=" + maxImg + " PANEL=" + panels;
  document.body.appendChild(pre);
})();
</script>
"""


@pytest.mark.skipif(not os.path.exists(CHROME), reason="Google Chrome is not installed")
def test_t85_page_escapes_db_text_in_chrome(db: Path, tmp_path: Path) -> None:
    """Hostile text in every db field, plus a text turns on an ERROR row written with raw SQL.
    Headless Chrome opens every cell panel: no <img> element may appear."""
    import subprocess

    tools = [{"name": "get_order" + CHROME_HOSTILE, "shown_name": "lookup" + CHROME_HOSTILE, "description": CHROME_HOSTILE}]
    long_value = CHROME_HOSTILE + "x" * 80   # longer than the 60-char limit: the .ell path runs
    for experiment in ("exp" + CHROME_HOSTILE, "exp-b"):
        log = eval_log(db, experiment=experiment, model="m" + CHROME_HOSTILE, label="l" + CHROME_HOSTILE,
                       harness="h" + CHROME_HOSTILE, tools=tools, system_prompt=CHROME_HOSTILE, batch="b" + CHROME_HOSTILE + experiment)
        log.case("c01" + CHROME_HOSTILE, "q" + CHROME_HOSTILE, ["get_order"],
                 [{"tool": "get_order" + CHROME_HOSTILE, "args": {"k" + CHROME_HOSTILE: long_value, "n": CHROME_HOSTILE}}],
                 passed=False, reason="r" + CHROME_HOSTILE, answer="a" + CHROME_HOSTILE, turns=2)
        log.close()
        err = eval_log(db, experiment=experiment, model="m" + CHROME_HOSTILE, label="l" + CHROME_HOSTILE,
                       harness="h" + CHROME_HOSTILE, tools=tools, system_prompt=CHROME_HOSTILE, batch="b" + CHROME_HOSTILE + experiment)
        err.error("c01" + CHROME_HOSTILE, "q" + CHROME_HOSTILE, ["get_order"], reason="e" + CHROME_HOSTILE)
        err.close()
    conn = sqlite3.connect(db)
    conn.execute("UPDATE cases SET turns = ? WHERE verdict = 'ERROR'", (CHROME_HOSTILE,))   # a hand-edited file
    conn.commit()
    conn.close()

    out = tmp_path / "report.html"
    assert cli.main([str(db), "-o", str(out)]) == 0
    html = out.read_text(encoding="utf-8")
    head, tail = html.rsplit("</body>", 1)
    probed = tmp_path / "probed.html"
    probed.write_text(head + PROBE + "</body>" + tail, encoding="utf-8")

    proc = subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-first-run", "--disable-extensions",
         f"--user-data-dir={tmp_path / 'chrome-profile'}",
         "--dump-dom", probed.as_uri()],
        capture_output=True, text=True, timeout=60)
    match = re.search(r'<pre id="probe">IMG=(\d+) PANEL=(\d+)</pre>', proc.stdout)
    assert match, f"probe did not run. stderr: {proc.stderr[-2000:]}"
    images, panels = int(match.group(1)), int(match.group(2))
    assert panels > 0, "no cell panel was opened"
    assert images == 0, f"{images} <img> element(s) made from db text: HTML is not escaped"


COMPARE_PROBE = """<script>
(() => {
  const out = [];
  const tick = key => { const box = document.querySelector(`[data-pick="${key}"]`); box.checked = !box.checked; box.dispatchEvent(new Event("change", {bubbles: true})); };
  const look = () => [document.querySelectorAll(".cmp2 .panel").length,
                      [...document.querySelectorAll(".cmp2 .badge")].map(b => b.textContent).join(""),
                      document.querySelectorAll("input[data-pick]:disabled").length].join(",");
  document.querySelector('button[data-col][data-case="1"]').click();   // a normal panel is open
  tick("0-0"); out.push(look());   // 1 picked: no panels yet
  tick("0-1"); out.push(look() + "," + document.querySelectorAll("tr.detail").length);   // 2 picked: A and B, 2 boxes off, normal panel closed
  tick("0-0"); out.push(look());   // untick A: nothing is off again
  tick("1-0"); out.push(look());   // pick another: 2 again
  document.querySelector("[data-unpick]").click(); out.push(look());   // Clear
  const pre = document.createElement("pre");
  pre.id = "probe";
  pre.textContent = out.join("|");
  document.body.appendChild(pre);
})();
</script>
"""


@pytest.mark.skipif(not os.path.exists(CHROME), reason="Google Chrome is not installed")
def test_compare_two_cells_in_chrome(db: Path, add_run, tmp_path: Path) -> None:
    """Tick 2 cells: their 2 panels show as A and B, and the other boxes are off until one is unticked."""
    import subprocess

    for model in ("haiku", "sonnet"):
        add_run({"c01": "PASS", "c02": "FAIL"}, model=model, batch="b1")
    out = tmp_path / "report.html"
    assert cli.main([str(db), "-o", str(out)]) == 0
    head, tail = out.read_text(encoding="utf-8").rsplit("</body>", 1)
    probed = tmp_path / "probed.html"
    probed.write_text(head + COMPARE_PROBE + "</body>" + tail, encoding="utf-8")

    proc = subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-first-run", "--disable-extensions",
         f"--user-data-dir={tmp_path / 'chrome-profile'}",
         "--dump-dom", probed.as_uri()],
        capture_output=True, text=True, timeout=60)
    match = re.search(r'<pre id="probe">([^<]*)</pre>', proc.stdout)
    assert match, f"probe did not run. stderr: {proc.stderr[-2000:]}"
    # each step: panels in the compare box, their badges, disabled boxes
    assert match.group(1).split("|") == ["0,,0", "2,AB,2,0", "0,,0", "2,AB,2", "0,,0"]
