import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from safeloop.agents.providers.fake import FakeProvider
from safeloop.benchmarks.metrics import RunResult, compare, summarize
from safeloop.benchmarks.runner import load_tasks, paired, run_benchmark, write_report
from tests.helpers import ScriptedSandbox, fail_run, ok_run

DS = Path(__file__).resolve().parents[2] / "src/safeloop/benchmarks/datasets"


@pytest.mark.parametrize("suite,number", [("v1", 8), ("v2", 12)])
def test_dataset_is_valid_and_tests_pass_against_reference_solutions(suite, number):
    """Runs repo-owned, trusted reference fixtures (NOT model output) to validate the tests."""
    _, tasks = load_tasks(suite)
    refs = json.loads((DS / f"reference_solutions_{suite}.json").read_text())
    assert number == len(tasks) == len({t["id"] for t in tasks}) == len(refs)
    for t in tasks:
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "solution.py").write_text(refs[t["id"]])
            (Path(d) / "test_solution.py").write_text(t["tests"])
            (Path(d) / "test_hidden.py").write_text(t.get("hidden_tests", ""))
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", d],
                               capture_output=True, text=True, cwd=d)
            assert r.returncode == 0, (t["id"], r.stdout[-500:])


def test_metrics_math_and_missing_data():
    mk = lambda **kw: RunResult(**{"task_id": "t", "config": "C", "repeat": 0, "status": "SUCCESS", "attempts": 1,
                                   "first_attempt_success": True, "regression": False, "executed_attempts": 1,
                                   "duration": 1.0, "cost_usd": None, **kw})
    runs = [mk(), mk(status="FAILED_VERIFICATION", attempts=3, first_attempt_success=False, executed_attempts=3,
                     regression=True, duration=3.0),
            mk(status="PROVIDER_ERROR", attempts=1, first_attempt_success=False, executed_attempts=0)]
    s = summarize("C", runs)
    assert s.n_runs == 3 and abs(s.pass_at_1 - 1 / 3) < 1e-9 and abs(s.final_success_rate - 1 / 3) < 1e-9
    assert s.regression_denominator == 1 and s.regression_rate == 1.0
    assert s.cost_per_task is None and s.cost_known_runs == 0 and s.cost_per_successful_task is None
    assert s.failure_breakdown == {"functional": 1, "provider": 1} and abs(s.provider_error_rate - 1 / 3) < 1e-9
    assert summarize("A", []).pass_at_1 is None


def test_harness_selftest_compares_configs(tmp_path):
    """Scripted provider fails first, succeeds second for every task: A/B must fail, C must pass."""
    _, tasks = load_tasks()
    tasks = tasks[:3]
    bad, good = "def f():\n    return 0  # BAD\n", "def f():\n    return 1  # GOOD\n"
    sb = ScriptedSandbox({"# GOOD": ok_run(), "# BAD": fail_run()})
    res = run_benchmark(lambda t, c, r: FakeProvider([bad, good]), sb, tasks=tasks, repeats=2)
    by = {k: summarize(k, [r for r in res if r.config == k]) for k in "ABC"}
    assert by["A"].final_success_rate == by["B"].final_success_rate == 0.0
    assert by["C"].final_success_rate == 1.0 and by["C"].pass_at_1 == 0.0
    assert by["C"].n_runs == 6 and by["C"].median_repair_attempts == 1
    assert by["C"].regression_rate == 0.0 and by["C"].cost_per_task is None  # fake never reports cost
    md = write_report(res, tmp_path, model="fake", repeats=2, harness_selftest=True).read_text()
    assert "HARNESS SELF-TEST" in md and "n/a (not measured)" in md


def _result(config, task, correct, repeat=0, status=None):
    return RunResult(task_id=task, config=config, repeat=repeat, status=status or ("SUCCESS" if correct else "FAILED_VERIFICATION"),
                     attempts=1, first_attempt_success=correct, regression=False, executed_attempts=1, duration=1.0,
                     cost_usd=None, hidden_passed=correct if (status or correct) else None)


def test_a_solution_accepted_but_wrong_on_hidden_tests_is_not_correct():
    s = summarize("C", [_result("C", "t1", True), _result("C", "t2", False, status="SUCCESS"), _result("C", "t3", False)])
    assert s.correct_rate == 1 / 3 and s.wrongly_accepted == 1 and s.final_success_rate == 2 / 3


def test_comparison_pairs_the_same_task_and_repeat():
    runs = [_result("A", f"t{i}", i < 2) for i in range(6)] + [_result("C", f"t{i}", 1 <= i < 5) for i in range(6)]
    c = compare(runs, "A", "C")
    assert (c.gained, c.lost, c.pairs) == (3, 1, 6) and abs(c.difference - 2 / 6) < 1e-9
    assert c.low < c.difference < c.high


def test_methods_share_the_first_answer_and_blind_retries_see_no_failure():
    class Model(FakeProvider):
        seed = None
        asked = []

        def generate_code(self, prompt, *, timeout):
            self.asked.append((prompt, self.seed))
            return super().generate_code(prompt, timeout=timeout)

    model = Model(["def f():\n    return 0  # BAD\n"])
    sb = ScriptedSandbox({"# BAD": fail_run()})
    res = run_benchmark(paired(model), sb, configs=("A", "R", "C"), tasks=load_tasks("v2")[1][:1], repeats=1)
    assert [r.attempts for r in res] == [1, 3, 2]  # C stops: the model repeats itself
    prompts = [p for p, _ in model.asked]
    assert len(model.asked) == 1 + 2 + 1  # the first answer is asked once for the three methods
    assert prompts[0] == prompts[1] == prompts[2] and "Failed tests" in prompts[3]
    assert len({seed for _, seed in model.asked[:3]}) == 3
    assert not any("hidden" in p or load_tasks("v2")[1][0]["hidden_tests"][60:120] in p for p in prompts)


def test_a_method_that_never_succeeds_is_measured_as_never_correct():
    refused = RunResult("t", "A", 0, "FAILED_VERIFICATION", 1, False, False, 1, 1.0, None)
    assert summarize("A", [refused]).correct_rate == 0
    accepted = RunResult("t", "A", 0, "SUCCESS", 1, True, False, 1, 1.0, None)
    assert summarize("A", [refused, accepted]).correct_rate is None  # its hidden tests were not run
