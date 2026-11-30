"""Eval runner — executes a dataset against a system under test.

System under test: `solve(input, case) -> Any`.
Runner handles: tracing, timeouts, metric dispatch, judge routing,
error capture, aggregation.
"""
from __future__ import annotations

import signal
from typing import Any, Callable, Optional

from .cases import Dataset, EvalCase, validate_dataset
from .judge import JudgeFn, keyword_judge
from .metrics import aggregate, score_case
from .tracing import Tracer

SolveFn = Callable[[Any, EvalCase], Any]


class _Timeout(Exception):
    pass


def _alarm_handler(signum, frame):
    raise _Timeout()


class EvalRunner:
    def __init__(self, solve: SolveFn,
                 judge: Optional[JudgeFn] = None,
                 pass_threshold: float = 1.0,
                 tracer: Optional[Tracer] = None):
        self.solve = solve
        self.judge = judge or keyword_judge
        self.pass_threshold = pass_threshold
        self.tracer = tracer or Tracer()

    def run_case(self, case: EvalCase) -> dict:
        span = self.tracer.begin(case.id, case.input, case.expected,
                                 case.tags)
        actual, error = None, None
        try:
            if case.timeout_s and hasattr(signal, "SIGALRM"):
                signal.signal(signal.SIGALRM, _alarm_handler)
                signal.setitimer(signal.ITIMER_REAL, case.timeout_s)
            try:
                actual = self.solve(case.input, case)
            finally:
                if case.timeout_s and hasattr(signal, "SIGALRM"):
                    signal.setitimer(signal.ITIMER_REAL, 0)
        except _Timeout:
            error = f"timeout after {case.timeout_s}s"
        except Exception as e:  # noqa: BLE001 — capture all solve errors
            error = f"{type(e).__name__}: {e}"

        if case.expect_error:
            # negative test: pass iff the system under test failed
            score = 1.0 if error is not None else 0.0
            passed = error is not None
            span.finish(actual=actual, score=score, passed=passed,
                        error=error)
            return {
                "case_id": case.id, "score": score, "passed": passed,
                "actual": actual, "error": error,
                "latency_ms": span.latency_ms, "tags": case.tags,
                "judge_reason": None,
            }

        score, judge_reason = 0.0, None
        if error is None:
            if case.metric == "judge":
                j = self.judge(case.rubric or "", case.input,
                               actual, case.expected)
                score = float(j.get("score", 0.0))
                judge_reason = j.get("reason")
            else:
                try:
                    score = score_case(case, actual)
                except Exception as e:  # noqa: BLE001
                    error = f"scorer error: {e}"
                    score = 0.0

        passed = (error is None and score >= self.pass_threshold)
        span.finish(actual=actual, score=score, passed=passed,
                    error=error)
        return {
            "case_id": case.id, "score": round(score, 4),
            "passed": passed, "actual": actual, "error": error,
            "latency_ms": span.latency_ms, "tags": case.tags,
            "judge_reason": judge_reason,
        }

    def run(self, dataset: Dataset, tag: Optional[str] = None) -> dict:
        problems = validate_dataset(dataset)
        if problems:
            return {"status": "invalid_dataset", "problems": problems,
                    "run_id": self.tracer.run_id}
        cases = dataset.by_tag(tag) if tag else dataset.cases
        results = [self.run_case(c) for c in cases]
        agg = aggregate(results)
        return {
            "status": "completed", "run_id": self.tracer.run_id,
            "dataset": dataset.name, "dataset_version": dataset.version,
            "tag_filter": tag, "results": results, "summary": agg,
        }
