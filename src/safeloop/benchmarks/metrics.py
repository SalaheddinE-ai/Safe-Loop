"""Benchmark metrics with explicit denominators. Missing data yields None ("Not yet measured")."""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field


@dataclass
class RunResult:
    task_id: str
    config: str
    repeat: int
    status: str
    attempts: int
    first_attempt_success: bool
    regression: bool
    executed_attempts: int
    duration: float
    cost_usd: float | None  # None when no cost was reported/estimated
    termination_reason: str = ""
    hidden_passed: bool | None = None  # tests the model never saw; None when not measured

    @property
    def correct(self) -> bool:
        """Accepted by the acceptance tests AND by the hidden ones."""
        return self.status == "SUCCESS" and self.hidden_passed is True


@dataclass
class Summary:
    config: str
    n_runs: int
    pass_at_1: float | None
    final_success_rate: float | None
    regression_rate: float | None
    regression_denominator: int
    mean_repair_attempts: float | None
    median_repair_attempts: float | None
    cost_per_task: float | None
    cost_known_runs: int
    cost_per_successful_task: float | None
    median_latency: float | None
    p95_latency: float | None
    provider_error_rate: float | None
    sandbox_failure_rate: float | None
    budget_exhaustion_rate: float | None
    failure_breakdown: dict[str, int] = field(default_factory=dict)
    correct_rate: float | None = None  # accepted and right on the hidden tests
    wrongly_accepted: int | None = None  # accepted but wrong on the hidden tests
    model_calls: int = 0


def _p95(xs: list[float]) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, round(0.95 * len(xs) + 0.5) - 1))]


def _rate(num: int, den: int) -> float | None:
    return num / den if den else None


FAIL_CLASS = {"FAILED_VERIFICATION": "functional", "PROVIDER_ERROR": "provider",
              "SANDBOX_ERROR": "infrastructure", "BLOCKED_BY_POLICY": "policy_block",
              "BUDGET_EXHAUSTED": "budget", "DEADLINE_EXCEEDED": "deadline", "CANCELLED": "cancelled"}


def summarize(config: str, runs: list[RunResult]) -> Summary:
    n = len(runs)
    succ = [r for r in runs if r.status == "SUCCESS"]
    multi = [r for r in runs if r.executed_attempts >= 2]  # regression needs >=2 executed attempts
    repairs = [r.attempts - 1 for r in runs if r.attempts >= 1]
    known = [r for r in runs if r.cost_usd is not None]
    succ_known = [r for r in succ if r.cost_usd is not None]
    lat = [r.duration for r in runs]
    hidden = all(r.hidden_passed is not None for r in succ)  # a refused run is known not to be correct
    breakdown: dict[str, int] = {}
    for r in runs:
        if r.status != "SUCCESS":
            k = FAIL_CLASS.get(r.status, r.status.lower())
            breakdown[k] = breakdown.get(k, 0) + 1
    return Summary(
        config=config, n_runs=n,
        pass_at_1=_rate(sum(r.first_attempt_success for r in runs), n),
        final_success_rate=_rate(len(succ), n),
        regression_rate=_rate(sum(r.regression for r in multi), len(multi)),
        regression_denominator=len(multi),
        mean_repair_attempts=statistics.mean(repairs) if repairs else None,
        median_repair_attempts=statistics.median(repairs) if repairs else None,
        cost_per_task=(sum(r.cost_usd for r in known) / len(known)) if known else None,  # type: ignore[misc]
        cost_known_runs=len(known),
        cost_per_successful_task=(sum(r.cost_usd for r in succ_known) / len(succ_known)) if succ_known else None,  # type: ignore[misc]
        median_latency=statistics.median(lat) if lat else None, p95_latency=_p95(lat),
        provider_error_rate=_rate(sum(r.status == "PROVIDER_ERROR" for r in runs), n),
        sandbox_failure_rate=_rate(sum(r.status == "SANDBOX_ERROR" for r in runs), n),
        budget_exhaustion_rate=_rate(sum(r.status == "BUDGET_EXHAUSTED" for r in runs), n),
        failure_breakdown=breakdown,
        correct_rate=_rate(sum(r.correct for r in runs), n) if hidden else None,
        wrongly_accepted=sum(r.hidden_passed is False for r in succ) if hidden else None,
        model_calls=sum(r.attempts for r in runs),
    )


@dataclass
class Comparison:
    """Same task, same repeat, same first answer of the model: only the method differs."""
    base: str
    other: str
    pairs: int
    gained: int  # right with `other` only
    lost: int  # right with `base` only
    difference: float
    low: float
    high: float  # 95 % interval, resampling whole tasks


def compare(runs: list[RunResult], base: str, other: str, draws: int = 10_000) -> Comparison:
    right = {(r.config, r.task_id, r.repeat): r.correct for r in runs}
    by_task: dict[str, list[int]] = {}
    for (config, task, repeat), ok in right.items():
        if config == base and (other, task, repeat) in right:
            by_task.setdefault(task, []).append(right[other, task, repeat] - ok)
    every = [d for ds in by_task.values() for d in ds]
    if not every:
        raise ValueError(f"no pair of runs between {base} and {other}")
    rng, tasks = random.Random(0), list(by_task.values())
    means = []
    for _ in range(draws):
        drawn = [d for ds in rng.choices(tasks, k=len(tasks)) for d in ds]
        means.append(sum(drawn) / len(drawn))
    means.sort()
    return Comparison(base, other, len(every), every.count(1), every.count(-1), sum(every) / len(every),
                      means[int(0.025 * draws)], means[int(0.975 * draws)])
