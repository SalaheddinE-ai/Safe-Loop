"""Benchmark runner. Requires a real sandbox for real results. Never writes numbers it did not measure."""
from __future__ import annotations

import json
import zlib
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from ..agents.providers.base import CodeProvider, ProviderResponse
from ..core.config import Settings
from ..domain.enums import FailureCategory
from ..domain.models import CodeArtifact, TaskSpec, VerificationResult
from ..sandbox.base import Sandbox
from ..verification.test_runner import execute_and_verify
from ..workflow.graph import Deps, run_task
from .baselines import CONFIGS
from .metrics import RunResult, Summary, compare, summarize

DATASETS = Path(__file__).parent / "datasets"


def load_tasks(suite: str = "v1") -> tuple[str, list[dict]]:
    d = json.loads((DATASETS / f"tasks_{suite}.json").read_text())
    return d["version"], d["tasks"]


class PairedProvider:
    """Gives every method the same first answer to the same task.

    The seed depends on the task, the repeat and the number of the call. An identical question
    with the same seed is answered from `answers` instead of asking the model twice.
    """

    def __init__(self, model, answers: dict, seed: int):
        self._model, self._answers, self._seed, self._calls = model, answers, seed, 0
        self.name = model.name

    def generate_code(self, prompt: str, *, timeout: float) -> ProviderResponse:
        key = (prompt, self._seed + self._calls)
        if key not in self._answers:
            self._model.seed = key[1]
            self._answers[key] = self._model.generate_code(prompt, timeout=timeout)
        self._calls += 1
        r = self._answers[key]
        return ProviderResponse(r.text, r.usage.model_copy())

    repair_code = generate_code

    def get_model_metadata(self) -> dict[str, str]:
        return self._model.get_model_metadata()

    def estimate_cost(self, prompt: str) -> float | None:
        return self._model.estimate_cost(prompt)


def paired(model) -> Callable[[dict, str, int], CodeProvider]:
    answers: dict = {}
    return lambda task, _config, repeat: PairedProvider(
        model, answers, zlib.crc32(task["id"].encode()) % 1_000_000 + 1000 * repeat)


def passes_hidden_tests(sandbox: Sandbox, artifact: CodeArtifact, tests: str) -> bool | None:
    seen = VerificationResult(task_id=artifact.task_id, artifact_id=artifact.artifact_id,
                              syntax_valid=True, static_checks_passed=True)
    result = execute_and_verify(sandbox, artifact, tests, seen)
    return None if result.failure_category == FailureCategory.INFRASTRUCTURE else result.acceptance_met


def run_benchmark(provider_factory: Callable[[dict, str, int], CodeProvider], sandbox: Sandbox, *,
                  configs: tuple[str, ...] = ("A", "B", "C"), repeats: int = 1, max_attempts: int = 3,
                  tasks: list[dict] | None = None, settings: Settings | None = None,
                  timeout_seconds: float = 1800.0, max_cost: float = 1.0) -> list[RunResult]:
    """provider_factory(task, config_key, repeat) -> provider (fresh per run)."""
    if tasks is None:
        _, tasks = load_tasks()
    results: list[RunResult] = []
    for cfg_key in configs:
        cfg = CONFIGS[cfg_key]
        for rep in range(repeats):
            for t in tasks:
                spec = TaskSpec(user_request=t["request"], test_strategy=t["tests"],
                                maximum_attempts=cfg.max_attempts or max_attempts,
                                timeout_seconds=timeout_seconds, maximum_cost=max_cost)
                seen: list[int] = []
                last: list[CodeArtifact] = []

                def on_attempt(task, rec, art, ver, seen=seen, last=last):
                    last[:] = [art] if art is not None else []
                    if ver is not None and (ver.tests_passed + ver.tests_failed) > 0:
                        seen.append(ver.tests_passed)

                deps = Deps(provider=provider_factory(t, cfg_key, rep), sandbox=sandbox,
                            settings=settings or Settings(model_call_timeout_seconds=300),  # local models are slow
                            static_policy=cfg.static_policy, feedback=cfg.feedback,
                            on_attempt=on_attempt)
                rep_ = run_task(spec, deps)
                regression = any(seen[i] < max(seen[:i]) for i in range(1, len(seen)))
                hidden = None
                if rep_.final_status.value == "SUCCESS" and "hidden_tests" in t:
                    hidden = passes_hidden_tests(sandbox, last[0], t["hidden_tests"])
                results.append(RunResult(
                    task_id=t["id"], config=cfg_key, repeat=rep, status=rep_.final_status.value,
                    attempts=rep_.attempt_count,
                    first_attempt_success=(rep_.final_status.value == "SUCCESS" and rep_.attempt_count == 1),
                    regression=regression, executed_attempts=len(seen), duration=rep_.total_duration,
                    cost_usd=rep_.total_cost_usd if any(s.value != "UNAVAILABLE" for s in rep_.cost_sources)
                    else None,
                    termination_reason=rep_.termination_reason.value, hidden_passed=hidden))
    return results


def write_report(results: list[RunResult], out_dir: Path, *, model: str, repeats: int,
                 harness_selftest: bool = False, suite: str = "v1") -> Path:
    version, tasks = load_tasks(suite)
    out_dir.mkdir(parents=True, exist_ok=True)
    summaries: list[Summary] = [summarize(k, [r for r in results if r.config == k])
                                for k in sorted({r.config for r in results})]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    meta = {"benchmark_version": version, "n_tasks": len(tasks), "repeats": repeats, "model": model,
            "generated_at": stamp, "harness_selftest": harness_selftest}
    (out_dir / f"run_{stamp}.json").write_text(json.dumps(
        {"meta": meta, "summaries": [asdict(s) for s in summaries], "runs": [asdict(r) for r in results]}, indent=1))

    def f(x, pct=False):
        return "n/a (not measured)" if x is None else (f"{x:.1%}" if pct else f"{x:.3f}")
    lines = [f"# Benchmark run {stamp}", "",
             f"Benchmark v{version}; {len(tasks)} tasks x {repeats} repeat(s); model: {model}.", ""]
    if harness_selftest:
        lines += [("> **HARNESS SELF-TEST: scripted provider/sandbox. These numbers validate the harness only "
                  "and say nothing about model quality.**"), ""]
    lines += ["A small benchmark does not establish universal performance.", "",
              ("| Config | runs | pass@1 | final success | regression (denominator) | median repairs | "
              "cost/task (known n) | median lat (s) | p95 lat (s) | provider err | sandbox fail | budget exh |"),
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in summaries:
        lines.append(f"| {s.config} | {s.n_runs} | {f(s.pass_at_1, True)} | {f(s.final_success_rate, True)} | "
                     f"{f(s.regression_rate, True)} ({s.regression_denominator}) | {f(s.median_repair_attempts)} | "
                     f"{f(s.cost_per_task)} ({s.cost_known_runs}) | {f(s.median_latency)} | {f(s.p95_latency)} | "
                     f"{f(s.provider_error_rate, True)} | {f(s.sandbox_failure_rate, True)} | "
                     f"{f(s.budget_exhaustion_rate, True)} |")
    if any(r.hidden_passed is not None for r in results):
        lines += ["", "Correct = accepted, then right on the hidden tests, which the model never sees.", "",
                  "| Config | correct | wrongly accepted | model calls |", "|---|---|---|---|"]
        lines += [f"| {s.config} | {f(s.correct_rate, True)} | {s.wrongly_accepted} | {s.model_calls} |"
                  for s in summaries]
        have = {s.config for s in summaries}
        lines += ["", "| Compared | gained | lost | pairs | difference (95 % interval) |", "|---|---|---|---|---|"]
        for base, other in (("A", "C"), ("R", "C"), ("A", "R")):
            if {base, other} <= have:
                c = compare(results, base, other)
                lines.append(f"| {base} to {other} | {c.gained} | {c.lost} | {c.pairs} | "
                             f"{c.difference:+.1%} ({c.low:+.1%} to {c.high:+.1%}) |")
    path = out_dir / f"run_{stamp}.md"
    path.write_text("\n".join(lines) + "\n")
    return path
