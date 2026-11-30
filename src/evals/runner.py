"""Eval runner — executes a dataset against a system under test.

System under test: `solve(input, case) -> Any`.

Features:
- parallel execution via ThreadPoolExecutor (workers=N)
- per-case timeouts enforced via future.result(timeout)
- optional result cache keyed by (case.id, input hash)
- tracing spans per case; run metadata (timestamp, workers)
- judge routing, expect_error semantics, tag/split filters
"""
from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
from typing import Any, Callable, Optional

from .cases import Dataset, EvalCase, validate_dataset
from .judge import JudgeFn, keyword_judge
from .metrics import aggregate, score_case
from .tracing import Tracer

SolveFn = Callable[[Any, EvalCase], Any]


class _Timeout(Exception):
    pass


def _input_hash(inp: Any) -> str:
    return hashlib.sha256(
        json.dumps(inp, sort_keys=True, default=str).encode()).hexdigest()[:16]


class EvalRunner:
    def __init__(self, solve: SolveFn,
                 judge: Optional[JudgeFn] = None,
                 pass_threshold: float = 1.0,
                 tracer: Optional[Tracer] = None,
                 workers: int = 1,
                 cache: Optional[dict] = None):
        self.solve = solve
        self.judge = judge or keyword_judge
        self.pass_threshold = pass_threshold
        self.tracer = tracer or Tracer()
        self.workers = max(1, workers)
        self.cache = cache if cache is not None else {}

    # -- single case ---------------------------------------------------------
    def _solve_with_timeout(self, case: EvalCase) -> Any:
        return self.solve(case.input, case)

    def run_case(self, case: EvalCase) -> dict:
        span = self.tracer.begin(case.id, case.input, case.expected,
                                 case.tags)
        key = (case.id, _input_hash(case.input))
        actual, error, cached = None, None, False

        if key in self.cache:
            actual, error, _ = self.cache[key]
            cached = True
            span.finish(actual=actual, score=None, passed=None,
                        error=error)
            span.input = {"_cached": True}
        else:
            try:
                # always solve in a worker thread so timeouts are enforced
                # even when dataset-level parallelism is off
                with ThreadPoolExecutor(max_workers=1) as ex:
                    fut = ex.submit(self._solve_with_timeout, case)
                    actual = fut.result(timeout=case.timeout_s)
            except FutTimeout:
                error = f"timeout after {case.timeout_s}s"
            except Exception as e:  # noqa: BLE001
                error = f"{type(e).__name__}: {e}"
            self.cache[key] = (actual, error, False)

        score, judge_reason = 0.0, None
        if case.expect_error:
            score = 1.0 if error is not None else 0.0
            passed = error is not None
        elif error is None:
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
            threshold = (case.pass_threshold
                         if case.pass_threshold is not None
                         else self.pass_threshold)
            passed = score >= threshold
        else:
            passed = False

        span.finish(actual=actual, score=score, passed=passed,
                    error=error)
        return {
            "case_id": case.id, "score": round(score, 4),
            "passed": passed, "actual": actual, "error": error,
            "latency_ms": span.latency_ms, "tags": case.tags,
            "split": case.split, "cached": cached,
            "judge_reason": judge_reason,
        }

    # -- dataset ---------------------------------------------------------------
    def run(self, dataset: Dataset, tag: Optional[str] = None,
            split: Optional[str] = None) -> dict:
        problems = validate_dataset(dataset)
        if problems:
            return {"status": "invalid_dataset", "problems": problems,
                    "run_id": self.tracer.run_id}
        cases = dataset.cases
        if tag:
            cases = [c for c in cases if tag in c.tags]
        if split:
            cases = [c for c in cases if c.split == split]

        t0 = time.time()
        if self.workers > 1 and len(cases) > 1:
            with ThreadPoolExecutor(max_workers=self.workers) as ex:
                results = list(ex.map(self.run_case, cases))
        else:
            results = [self.run_case(c) for c in cases]
        wall_ms = round((time.time() - t0) * 1000, 2)

        agg = aggregate(results)
        return {
            "status": "completed", "run_id": self.tracer.run_id,
            "dataset": dataset.name, "dataset_version": dataset.version,
            "tag_filter": tag, "split_filter": split,
            "workers": self.workers, "wall_ms": wall_ms,
            "results": results, "summary": agg,
        }
