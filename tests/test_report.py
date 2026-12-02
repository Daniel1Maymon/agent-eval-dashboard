"""Tests for reading the db and grouping it into a report."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_eval_dashboard.report import NoRunsFound, build_report, cell_word, load_runs


def report(db: Path, experiment: str | None = None) -> dict:
    return build_report(load_runs(db, experiment), title="t")


def test_t2_same_model_two_labels_gives_two_setups(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, model="haiku", label="clear")
    add_run({"c01": "FAIL"}, model="haiku", label="vague")
    names = [s["name"] for s in report(db)["setups"]]
    assert names == ["haiku · clear", "haiku · vague"]


def test_t2_same_setup_twice_gives_one_setup_with_two_runs(db: Path, add_run) -> None:
    add_run({"c01": "PASS"})
    add_run({"c01": "PASS"})
    (setup,) = report(db)["setups"]
    assert setup["runs"] == 2


@pytest.mark.parametrize("verdicts, word", [
    (["PASS"], "PASS"),
    (["FAIL"], "FAIL"),
    (["PASS", "PASS", "PASS"], "STABLE"),
    (["PASS", "FAIL", "PASS"], "FLAKY"),
    (["FAIL", "FAIL"], "ALWAYS FAILS"),
])
def test_t3_cell_word(verdicts: list[str], word: str) -> None:
    assert cell_word(verdicts) == word


def test_t3_cell_words_land_on_the_right_case(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "PASS", "c03": "FAIL"})
    add_run({"c01": "PASS", "c02": "FAIL", "c03": "FAIL"})
    words = {c["case_id"]: c["cells"][0]["word"] for c in report(db)["cases"]}
    assert words == {"c01": "STABLE", "c02": "FLAKY", "c03": "ALWAYS FAILS"}


@pytest.mark.parametrize("verdicts, word", [
    (["ERROR", "ERROR"], "ERROR"),
    (["PASS", "ERROR"], "PASS"),        # 1 judged run
    (["PASS", "PASS", "ERROR"], "STABLE"),
    ([], ""),
])
def test_t13_error_runs_do_not_count_as_runs(verdicts: list[str], word: str) -> None:
    assert cell_word(verdicts) == word


def test_t4_error_left_out_of_pass_rate(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "ERROR", "c03": "FAIL"})
    (setup,) = report(db)["setups"]
    assert (setup["passed"], setup["judged"]) == (1, 2)


def test_t6_experiment_filter(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a", model="haiku")
    add_run({"c01": "PASS"}, experiment="exp-b", model="opus")
    assert [r["model"] for r in load_runs(db, "exp-a")] == ["haiku"]
    assert [r["model"] for r in load_runs(db)] == ["haiku", "opus"]


def test_t9_no_runs_for_experiment(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a")
    with pytest.raises(NoRunsFound, match="no runs found for exp-z"):
        load_runs(db, "exp-z")


def test_t15_missing_file_is_no_runs_and_is_not_created(tmp_path: Path) -> None:
    missing = tmp_path / "nope.db"
    with pytest.raises(NoRunsFound, match="no runs found"):
        load_runs(missing, "exp-a")
    assert not missing.exists()


def test_t10_changed_input_is_flagged(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "PASS"}, inputs={"c01": "Where is order 1003?"})
    add_run({"c01": "PASS", "c02": "PASS"}, inputs={"c01": "Where is order 1004?"})
    cases = {c["case_id"]: c for c in report(db)["cases"]}
    assert cases["c01"]["input_changed"] is True
    assert cases["c01"]["input"] == "Where is order 1004?"   # latest
    assert cases["c02"]["input_changed"] is False


def test_t11_cost_per_run_and_not_recorded(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "PASS"}, label="paid", cost=0.01)
    add_run({"c01": "PASS", "c02": "PASS"}, label="paid", cost=0.01)
    add_run({"c01": "PASS"}, label="free", cost=None)
    paid, free = report(db)["setups"]
    assert paid["cost_total"] == pytest.approx(0.04)
    assert paid["cost_per_run"] == pytest.approx(0.02)
    assert free["cost_total"] is None and free["cost_per_run"] is None


def test_t12_same_inputs_flag(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, label="a")
    add_run({"c01": "PASS"}, label="b")
    assert report(db)["same_inputs"] is True
    add_run({"c01": "PASS"}, label="c",
            tools=[{"name": "get_order", "shown_name": "lookup", "description": "Gets information."}])
    assert report(db)["same_inputs"] is False


def test_t16_results_list_every_run_with_details(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, cost=0.002)
    add_run({"c01": "ERROR"})
    (cell,) = report(db)["cases"][0]["cells"]
    assert [r["run_no"] for r in cell["results"]] == [1, 2]
    assert [r["verdict"] for r in cell["results"]] == ["PASS", "ERROR"]
    assert cell["results"][0]["called"] == [{"tool": "get_order", "args": {"order_id": "1"}}]
    assert cell["results"][0]["cost_usd"] == 0.002
    assert (cell["passed"], cell["judged"], cell["errors"]) == (1, 1, 1)   # page shows "+1 error"


def test_t18_same_case_id_in_two_experiments_gives_separate_rows_and_setups(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a", inputs={"c01": "Where is order 1003?"})
    add_run({"c01": "FAIL"}, experiment="exp-b", inputs={"c01": "Reset my password"})
    r = report(db)   # no experiment filter

    assert [(c["experiment"], c["case_id"]) for c in r["cases"]] == [("exp-a", "c01"), ("exp-b", "c01")]
    assert [(s["experiment"], s["model"], s["label"]) for s in r["setups"]] == [
        ("exp-a", "haiku", "clear"), ("exp-b", "haiku", "clear")]
    assert [c["input_changed"] for c in r["cases"]] == [False, False]
    assert [[cell["word"] for cell in c["cells"]] for c in r["cases"]] == [["PASS", ""], ["", "FAIL"]]
    for s in r["setups"]:   # more than one experiment: the name shows it
        assert s["experiment"] in s["name"] and "haiku" in s["name"] and "clear" in s["name"]
    assert r["setups"][0]["name"] != r["setups"][1]["name"]


def test_t18_with_experiment_filter_is_one_row_one_setup(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, experiment="exp-a", inputs={"c01": "Where is order 1003?"})
    add_run({"c01": "FAIL"}, experiment="exp-b", inputs={"c01": "Reset my password"})
    r = report(db, "exp-a")
    (case,) = r["cases"]
    (setup,) = r["setups"]
    assert (case["experiment"], case["case_id"], case["input_changed"]) == ("exp-a", "c01", False)
    assert (setup["experiment"], setup["model"], setup["label"]) == ("exp-a", "haiku", "clear")
    assert setup["name"] == "haiku · clear"   # one experiment: no experiment in the name
    assert [cell["word"] for cell in case["cells"]] == ["PASS"]


def test_t19_cost_per_run_counts_only_runs_with_a_cost(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, cost=0.10)
    add_run({"c01": "PASS"}, cost=None)
    (setup,) = report(db)["setups"]
    assert setup["cost_total"] == pytest.approx(0.10)
    assert setup["cost_per_run"] == pytest.approx(0.10)


def test_t19_no_costs_at_all_is_still_not_recorded(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, cost=None)
    add_run({"c01": "PASS"}, cost=None)
    (setup,) = report(db)["setups"]
    assert setup["cost_total"] is None and setup["cost_per_run"] is None


def test_t20_not_a_sqlite_file_is_no_runs_found(tmp_path: Path) -> None:
    garbage = tmp_path / "evals.db"
    garbage.write_bytes(b"this is not sqlite\x00\xff" * 200)
    with pytest.raises(NoRunsFound, match="not an eval database"):
        load_runs(garbage)


# Tokens, turns, time on the page.
# Assumed names (spec gives the text, not the keys):
#   cell["stats"]            -> the averages line, e.g. "2.0k tok · 1.5 turns · 3.5 s" ("" or None = no line)
#   result["tokens"|"turns"|"seconds"] -> one run's own values in the case panel
#   setup["tokens_per_run"], setup["avg_seconds"] -> the 2 score cards (None = "not recorded")
# Formats: seconds always 1 decimal; tokens = the average rounded to an int,
#   "850 tok" under 1,000, else one decimal in thousands ("2.0k tok").


@pytest.mark.parametrize("runs, line", [
    pytest.param([{"tokens": 1500, "turns": 1, "seconds": 3}, {"tokens": 2500, "turns": 2, "seconds": 4}],
                 "2.0k tok · 1.5 turns · 3.5 s", id="T47"),
    pytest.param([{"tokens": 850}], "850 tok", id="T57-850"),
    pytest.param([{"tokens": 2040}], "2.0k tok", id="T57-2040"),
    pytest.param([{"tokens": 999}, {"tokens": 1000}, {"tokens": 1000}], "1.0k tok", id="T57-999.7"),
    pytest.param([{"seconds": 3.5}], "3.5 s", id="T58-only-seconds"),
    pytest.param([None], None, id="T58-no-values"),
])
def test_t47_cell_stats_line(db: Path, add_run, runs: list[dict | None], line: str | None) -> None:
    for stats in runs:
        add_run({"c01": "PASS"}, stats={"c01": stats} if stats else None)
    (cell,) = report(db)["cases"][0]["cells"]
    if line is None:   # no values: no line
        assert "stats" in cell and cell["stats"] in ("", None)
    else:
        assert cell["stats"] == line


def test_t48_panel_rows_show_each_runs_own_values(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, stats={"c01": {"tokens": 1500, "turns": 1, "seconds": 3}})
    add_run({"c01": "PASS"}, stats={"c01": {"tokens": 2500, "turns": 2, "seconds": 4}})
    (cell,) = report(db)["cases"][0]["cells"]
    assert [(r["tokens"], r["turns"], r["seconds"]) for r in cell["results"]] == [
        (1500, 1, 3), (2500, 2, 4)]


def test_t49_score_cards_tokens_per_run_and_avg_time(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "PASS"},
            stats={"c01": {"tokens": 1000, "seconds": 2}, "c02": {"tokens": 2000, "seconds": 4}})
    add_run({"c01": "PASS", "c02": "FAIL"},
            stats={"c01": {"tokens": 1000, "seconds": 3}, "c02": {"tokens": 4000, "seconds": 3}})
    (setup,) = report(db)["setups"]
    assert setup["tokens_per_run"] == pytest.approx(4000)   # (3000 + 5000) / 2 runs
    assert setup["avg_seconds"] == pytest.approx(3.0)       # (2 + 4 + 3 + 3) / 4 cases


def test_t50_no_tokens_no_seconds_cards_are_not_recorded(db: Path, add_run) -> None:
    add_run({"c01": "PASS"})
    (setup,) = report(db)["setups"]
    assert setup["tokens_per_run"] is None
    assert setup["avg_seconds"] is None


def test_t59_error_rows_left_out_of_averages(db: Path, add_run) -> None:
    add_run({"c01": "PASS"}, stats={"c01": {"tokens": 2000, "seconds": 3}})
    add_run({"c01": "ERROR"}, stats={"c01": {"seconds": 10}})
    r = report(db)
    (cell,) = r["cases"][0]["cells"]
    assert cell["stats"] == "2.0k tok · 3.0 s"
    (setup,) = r["setups"]
    assert setup["avg_seconds"] == pytest.approx(3.0)
    assert setup["tokens_per_run"] == pytest.approx(2000)


def test_t60_tokens_per_run_divides_by_runs_that_recorded_tokens(db: Path, add_run) -> None:
    add_run({"c01": "PASS", "c02": "PASS"}, stats={"c01": {"tokens": 1000}, "c02": {"tokens": 500}})
    add_run({"c01": "PASS", "c02": "PASS"}, stats={"c01": {"tokens": 2000}, "c02": {"tokens": 500}})
    add_run({"c01": "PASS", "c02": "PASS"})   # no tokens
    (setup,) = report(db)["setups"]
    assert setup["runs"] == 3
    assert setup["tokens_per_run"] == pytest.approx(2000)   # (1500 + 2500) / 2, not / 3
