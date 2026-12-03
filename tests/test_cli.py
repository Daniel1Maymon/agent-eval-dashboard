"""Tests for the command line."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from agent_eval_dashboard import cli
from agent_eval_dashboard.report import load_runs, render_html


def test_t0_console_script_help() -> None:
    script = Path(sys.executable).parent / "agent-eval-dashboard"
    result = subprocess.run([str(script), "--help"], capture_output=True, text=True)
    assert result.returncode == 0
    assert "--experiment" in result.stdout


def test_t7_end_to_end_page_has_case_ids_and_setup_names(db: Path, add_run, tmp_path: Path) -> None:
    add_run({"c01": "PASS", "c02": "FAIL"}, model="haiku", label="clear")
    add_run({"c01": "FAIL", "c02": "ERROR"}, model="haiku", label="vague")
    out = tmp_path / "report.html"
    assert cli.main([str(db), "--experiment", "exp-a", "-o", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    for text in ("c01", "c02", "haiku · clear", "haiku · vague"):
        assert text in page
    assert "/*__REPORT_DATA__*/" not in page            # data was put in
    assert "<script src" not in page and "<link" not in page   # self-contained


def test_t6_cli_shows_only_that_experiment(db: Path, add_run, tmp_path: Path) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a", model="haiku")
    add_run({"c01": "PASS"}, experiment="exp-b", model="opus")
    out = tmp_path / "report.html"
    assert cli.main([str(db), "--experiment", "exp-a", "-o", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "haiku" in page and "opus" not in page


def test_t9_cli_no_runs_exits_1_with_message(db: Path, add_run, tmp_path: Path, capsys) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a")
    out = tmp_path / "report.html"
    assert cli.main([str(db), "--experiment", "exp-z", "-o", str(out)]) == 1
    assert "no runs found for exp-z" in capsys.readouterr().err
    assert not out.exists()


def page_from(db: Path) -> str:
    """The real page data (build_page), as the -o file and the server make it."""
    from datetime import UTC, datetime

    from agent_eval_dashboard.report import build_page

    return render_html(build_page(load_runs(db), title="t", now=datetime.now(UTC)))


def test_t14_script_tag_in_answer_does_not_break_page(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, answer="</script><b>boom</b>")
    page = page_from(db)
    assert page.count("</script>") == 1
    assert "boom" in page   # the answer is still in the data, not dropped


def test_t17_comment_script_in_user_text_stays_escaped_in_data(db: Path) -> None:
    from importlib import resources

    from agent_eval_dashboard import EvalLog
    from agent_eval_dashboard.report import PLACEHOLDER

    nasty = "<!--<script>"
    log = EvalLog(db=db, experiment="exp-a", model="haiku", harness="sdk", label="clear",
                  tools=[{"name": "get_order", "description": "Look up one order."}])
    log.case("c01", f"input {nasty}", ["get_order"], [{"tool": "get_order", "args": {}}],
             passed=True, reason=f"reason {nasty}", answer=f"answer {nasty}")
    log.close()

    page = page_from(db)
    template = resources.files("agent_eval_dashboard").joinpath("template.html").read_text(encoding="utf-8")
    before, after = template.split(PLACEHOLDER)
    assert page.startswith(before) and page.endswith(after)
    data = page[len(before):len(page) - len(after)]

    assert "<" not in data                           # no raw < anywhere in the embedded data
    assert data.count("\\u003c!--\\u003cscript>") == 3   # input, reason, answer, each escaped
    assert page.count("<script>") == 1               # only the template's own tags
    assert page.count("</script>") == 1


def test_t20_cli_not_a_database_exits_1_without_traceback(tmp_path: Path) -> None:
    garbage = tmp_path / "evals.db"
    garbage.write_bytes(b"this is not sqlite\x00\xff" * 200)
    out = tmp_path / "report.html"
    script = Path(sys.executable).parent / "agent-eval-dashboard"
    result = subprocess.run([str(script), str(garbage), "-o", str(out)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "not an eval database" in result.stderr
    assert "Traceback" not in result.stderr
    assert not out.exists()


def test_t21_pyproject_requires_python_3_11() -> None:
    import tomllib

    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    assert data["project"]["requires-python"] == ">=3.11"


def test_t52_end_to_end_run_eval_then_command(db: Path, tmp_path: Path) -> None:
    from agent_eval_dashboard import AgentResult, run_eval

    async def my_agent(input, model):
        return AgentResult(calls=[{"tool": "get_order", "args": {"order_id": "1003"}}],
                           answer="It shipped.", tokens=2040, turns=2)

    run_eval(experiment="exp-e2e", label="clear", agent=my_agent, models=["haiku"], repeats=1,
             cases=[{"case_id": "c01", "input": "Where is order 1003?", "expected_tools": ["get_order"]},
                    {"case_id": "c02", "input": "Hi there", "expected_tools": []}],
             tools=[{"name": "get_order", "description": "Look up one order."}],
             harness="fake", db=str(db))
    out = tmp_path / "report.html"
    assert cli.main([str(db), "--experiment", "exp-e2e", "-o", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    for text in ("c01", "c02", "haiku · clear", "2.0k tok"):
        assert text in page


@pytest.mark.parametrize("with_o", [pytest.param(True, id="T61-with-o"),
                                    pytest.param(False, id="T61-without-o")])
def test_t61_old_db_command_exits_1_with_message_no_traceback(old_db: Path, tmp_path: Path, capsys,
                                                              monkeypatch, with_o: bool) -> None:
    import socketserver
    import sqlite3
    import webbrowser

    conn = sqlite3.connect(old_db)
    conn.executescript("""
        INSERT INTO runs VALUES ('r1', '2026-01-01T00:00:00Z', 'exp-a', 'haiku', 'sdk', 'clear', NULL, '[]');
        INSERT INTO cases VALUES ('r1', 'c01', 'q', '["get_order"]', '[]', 'FAIL', 'missing', NULL, NULL);
    """)
    conn.commit()
    conn.close()

    with pytest.raises(Exception, match="old evals.db, delete it"):
        load_runs(old_db)

    opened: list = []
    binds: list = []
    original_bind = socketserver.TCPServer.server_bind
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
    monkeypatch.setattr(socketserver.TCPServer, "server_bind",
                        lambda self: binds.append(self) or original_bind(self))
    monkeypatch.chdir(tmp_path)   # a command without -o must not write into the repo

    out = tmp_path / "report.html"
    argv = [str(old_db), "-o", str(out)] if with_o else [str(old_db)]
    assert cli.main(argv) == 1   # returns, does not raise: no traceback
    err = capsys.readouterr().err
    assert "old evals.db, delete it" in err
    assert "Traceback" not in err
    assert not out.exists()
    assert binds == []     # no port bound
    assert opened == []    # no browser opened


def test_demo_writes_page_with_every_cell_word(tmp_path: Path) -> None:
    out = tmp_path / "demo.html"
    db = tmp_path / "demo.db"
    assert cli.main(["demo", "--db", str(db), "-o", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    for text in ("claude-haiku-5-5", "claude-sonnet-5-5", "short prompt", "clear prompt",
                 "FLAKY", "STABLE", "ALWAYS FAILS", "TimeoutError"):
        assert text in page
    runs = load_runs(db)
    assert len(runs) == 12                       # 2 batches x 2 models x 3 repeats
    assert len({r["batch"] for r in runs}) == 2


def test_demo_refuses_a_file_that_exists(tmp_path: Path, capsys) -> None:
    db = tmp_path / "evals.db"
    db.write_bytes(b"real data")
    assert cli.main(["demo", "--db", str(db), "-o", str(tmp_path / "x.html")]) == 1
    assert "already exists" in capsys.readouterr().err
    assert db.read_bytes() == b"real data"


def test_demo_default_db_is_a_new_temp_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.main(["demo", "-o", "demo.html"]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["demo.html"]   # nothing else in the folder
