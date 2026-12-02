"""Tests for the command line."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from agent_eval_dashboard import cli
from agent_eval_dashboard.report import build_report, load_runs, render_html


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


def test_t14_script_tag_in_answer_does_not_break_page(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, answer="</script><b>boom</b>")
    page = render_html(build_report(load_runs(db), title="t"))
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

    page = render_html(build_report(load_runs(db), title="t"))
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
